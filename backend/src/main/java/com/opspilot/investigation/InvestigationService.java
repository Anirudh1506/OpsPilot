package com.opspilot.investigation;

import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.orm.ObjectOptimisticLockingFailureException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import com.opspilot.aiservice.AiServiceClient;
import com.opspilot.audit.AuditService;
import com.opspilot.auth.CurrentUser;
import com.opspilot.incident.Incident;
import com.opspilot.incident.IncidentRepository;
import com.opspilot.incident.IncidentStatus;
import com.opspilot.incident.IncidentStatusChangeRepository;

/**
 * Starts AI investigations, mirrors their progress into the incident lifecycle, and gates remediation on approval.
 *
 * The AI service owns investigation state; this service syncs a summary on read and from a background reconciler,
 * and applies the consequences: INVESTIGATING -> AWAITING_APPROVAL when remediation is proposed, RESOLVED when an
 * approved action is verified, FAILED when the investigation fails. Remote calls never run inside a transaction.
 */
@Service
public class InvestigationService {

    private static final Logger log = LoggerFactory.getLogger(InvestigationService.class);

    private final InvestigationRepository investigations;
    private final RemediationActionRepository actions;
    private final IncidentRepository incidents;
    private final IncidentStatusChangeRepository statusChanges;
    private final AiServiceClient ai;
    private final AuditService audit;
    private final TransactionTemplate tx;

    public InvestigationService(InvestigationRepository investigations, RemediationActionRepository actions, IncidentRepository incidents,
                                IncidentStatusChangeRepository statusChanges, AiServiceClient ai, AuditService audit, TransactionTemplate tx) {
        this.investigations = investigations;
        this.actions = actions;
        this.incidents = incidents;
        this.statusChanges = statusChanges;
        this.ai = ai;
        this.audit = audit;
        this.tx = tx;
    }

    public record Started(Investigation investigation, boolean created) {
    }

    /** Idempotent: if the incident already has an active investigation, that one is returned. */
    public Started start(CurrentUser user, UUID incidentId, int tokenBudget, String memoryStrategy) {
        var incident = incident(user, incidentId);
        var active = investigations.findFirstByIncidentIdAndStatusIn(incidentId, Investigation.ACTIVE);
        if (active.isPresent()) {
            return new Started(active.get(), false);
        }
        if (!incident.getStatus().allowedNext().contains(IncidentStatus.INVESTIGATING)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Incident is " + incident.getStatus() + " and can't be investigated");
        }
        var payload = new HashMap<String, Object>();
        payload.put("id", incident.getId());
        payload.put("title", incident.getTitle());
        payload.put("description", incident.getDescription());
        payload.put("severity", incident.getSeverity().name());
        payload.put("affected_services", incident.getAffectedServices());
        payload.put("detected_at", incident.getDetectedAt().toString());
        var remote = ai.startInvestigation(user.organizationId(), payload, tokenBudget, memoryStrategy);
        var id = UUID.fromString((String) remote.get("id"));
        try {
            return tx.execute(status -> {
                var fresh = incident(user, incidentId);
                var inv = investigations.save(new Investigation(id, user.organizationId(), incidentId, tokenBudget, memoryStrategy,
                        (String) remote.get("provider"), user.userId()));
                transition(fresh, IncidentStatus.INVESTIGATING, "AI investigation started", user.userId());
                audit.record(user.organizationId(), incidentId, user.userId(), "INVESTIGATION_STARTED",
                        Map.of("investigationId", id, "tokenBudget", tokenBudget, "memoryStrategy", memoryStrategy,
                                "provider", remote.get("provider")));
                investigations.flush();  // surface the one-active-investigation constraint inside this transaction
                return new Started(inv, true);
            });
        } catch (DataIntegrityViolationException e) {
            // A concurrent start won the race; stop our duplicate run and return theirs.
            ai.cancelInvestigation(id, user.organizationId());
            return new Started(investigations.findFirstByIncidentIdAndStatusIn(incidentId, Investigation.ACTIVE)
                    .orElseThrow(() -> new ResponseStatusException(HttpStatus.CONFLICT, "Concurrent investigation start")), false);
        }
    }

    public record View(Investigation investigation, Map<String, Object> progress) {
    }

    /** The latest investigation of an incident with its live progress (synced from the AI service when active). */
    public View latest(CurrentUser user, UUID incidentId) {
        incident(user, incidentId);
        var inv = investigations.findFirstByIncidentIdAndOrganizationIdOrderByCreatedAtDesc(incidentId, user.organizationId())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "No investigation for this incident"));
        Map<String, Object> remote = sync(inv.getId());
        if (remote == null) {
            remote = ai.getInvestigation(inv.getId(), inv.getOrganizationId());
        }
        @SuppressWarnings("unchecked")
        var progress = (Map<String, Object>) remote.getOrDefault("progress", Map.of());
        return new View(investigations.findById(inv.getId()).orElseThrow(), progress);
    }

    @Transactional(readOnly = true)
    public List<Investigation> history(CurrentUser user, UUID incidentId) {
        incident(user, incidentId);
        return investigations.findByIncidentIdAndOrganizationIdOrderByCreatedAtDesc(incidentId, user.organizationId());
    }

    @Transactional(readOnly = true)
    public List<RemediationAction> actions(CurrentUser user, UUID incidentId) {
        incident(user, incidentId);
        return actions.findByIncidentIdAndOrganizationIdOrderByCreatedAtAsc(incidentId, user.organizationId());
    }

    @Transactional(readOnly = true)
    public List<RemediationAction> pendingApprovals(CurrentUser user) {
        return actions.findByOrganizationIdAndStatusOrderByCreatedAtAsc(user.organizationId(), "PENDING");
    }

    /** ADMIN approves or rejects one proposed action. Once every action is decided, the investigation resumes. */
    public RemediationAction decide(CurrentUser user, UUID incidentId, UUID actionId, boolean approved, String reason) {
        if (!"ADMIN".equals(user.role())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Only admins can approve or reject remediation");
        }
        var action = tx.execute(status -> {
            var a = actions.findByIdAndIncidentIdAndOrganizationId(actionId, incidentId, user.organizationId())
                    .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Action not found"));
            try {
                a.decide(approved, user.userId(), reason);
            } catch (IllegalStateException e) {
                throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
            }
            var details = new HashMap<String, Object>();
            details.put("actionId", a.getId());
            details.put("action", a.getActionType() + " " + a.getTargetService());
            details.put("parameters", Objects.toString(a.getConfigKey() != null ? a.getConfigKey() : a.getTargetVersion(), ""));
            details.put("reason", reason == null ? "" : reason);
            details.put("evidenceIds", a.getEvidenceIds());
            details.put("investigationId", a.getInvestigationId());
            audit.record(user.organizationId(), incidentId, user.userId(), approved ? "REMEDIATION_APPROVED" : "REMEDIATION_REJECTED", details);
            return a;
        });
        submitDecisionsIfComplete(action.getInvestigationId());
        return action;
    }

    /** Called when an incident is cancelled: stop its active investigation. */
    public void cancelActive(CurrentUser user, UUID incidentId) {
        investigations.findFirstByIncidentIdAndStatusIn(incidentId, Investigation.ACTIVE).ifPresent(inv -> {
            ai.cancelInvestigation(inv.getId(), user.organizationId());
            sync(inv.getId());
        });
    }

    private void submitDecisionsIfComplete(UUID investigationId) {
        var all = actions.findByInvestigationIdOrderByCreatedAtAsc(investigationId);
        if (all.isEmpty() || all.stream().anyMatch(a -> "PENDING".equals(a.getStatus()))) {
            return;
        }
        var decisions = new ArrayList<Map<String, Object>>();
        for (var a : all) {
            decisions.add(Map.of("action_id", a.getId(), "approved", "APPROVED".equals(a.getStatus()) || "EXECUTED".equals(a.getStatus()),
                    "decided_by", a.getDecidedBy().toString(), "reason", Objects.toString(a.getDecisionReason(), "")));
        }
        try {
            ai.submitDecisions(investigationId, all.get(0).getOrganizationId(), decisions);
        } catch (ResponseStatusException e) {
            // Decisions are stored; the reconciler resubmits them when the AI service is reachable again.
            log.warn("Could not submit decisions for investigation {}: {}", investigationId, e.getReason());
        }
    }

    /**
     * Pull the AI service's state and apply it. Returns the remote document, or null if the AI service is unreachable
     * (the stored summary is then served as-is).
     */
    public Map<String, Object> sync(UUID investigationId) {
        var inv = investigations.findById(investigationId).orElseThrow();
        Map<String, Object> remote;
        try {
            remote = ai.getInvestigation(inv.getId(), inv.getOrganizationId());
        } catch (RuntimeException e) {
            log.warn("Investigation {} not synced: {}", investigationId, e.getMessage());
            return null;
        }
        try {
            tx.executeWithoutResult(status -> apply(investigationId, remote));
        } catch (ObjectOptimisticLockingFailureException e) {
            log.debug("Investigation {} synced concurrently by another caller", investigationId);
        }
        if ("AWAITING_APPROVAL".equals(remote.get("status"))) {
            submitDecisionsIfComplete(investigationId);  // retry path for decisions that failed to reach the AI service
        }
        return remote;
    }

    @SuppressWarnings("unchecked")
    private void apply(UUID investigationId, Map<String, Object> remote) {
        var inv = investigations.findById(investigationId).orElseThrow();
        var progress = (Map<String, Object>) remote.getOrDefault("progress", Map.of());
        var usage = (Map<String, Object>) Objects.requireNonNullElse(progress.get("usage"), Map.of());
        var report = (Map<String, Object>) progress.get("report");
        var status = (String) remote.get("status");
        var outcome = (String) progress.get("outcome");
        boolean changed = inv.sync(status, (String) remote.get("completion_reason"), outcome, intOf(usage.get("total_tokens")),
                intOf(usage.get("llm_calls")), intOf(usage.get("tool_calls")), (String) remote.get("error"));
        if (!changed) {
            return;
        }
        var incident = incidents.findById(inv.getIncidentId()).orElseThrow();
        var org = inv.getOrganizationId();
        String rootCause = report == null ? null : (String) report.get("root_cause");
        switch (status) {
            case "AWAITING_APPROVAL" -> {
                if (actions.findByInvestigationIdOrderByCreatedAtAsc(inv.getId()).isEmpty()) {
                    for (var a : (List<Map<String, Object>>) progress.getOrDefault("actions", List.of())) {
                        actions.save(new RemediationAction(UUID.fromString((String) a.get("id")), org, inv.getIncidentId(), inv.getId(),
                                (String) a.get("type"), (String) a.get("service"), (String) a.get("key"), (String) a.get("value"),
                                (String) a.get("version"), Objects.toString(a.get("rationale"), ""), Objects.toString(a.get("risk"), ""),
                                (List<String>) a.getOrDefault("evidence_ids", List.of())));
                    }
                }
                incident.recordFindings(rootCause, null);
                transition(incident, IncidentStatus.AWAITING_APPROVAL, "Root cause identified; remediation awaiting approval", null);
                audit.record(org, incident.getId(), null, "INVESTIGATION_AWAITING_APPROVAL", findings(inv, report));
            }
            case "COMPLETED" -> {
                var results = (List<Map<String, Object>>) progress.getOrDefault("remediation_results", List.of());
                for (var r : results) {
                    actions.findById(UUID.fromString((String) r.get("action_id"))).ifPresent(a -> {
                        boolean ok = "mitigated".equals(r.get("outcome")) && Boolean.TRUE.equals(r.get("recovered"));
                        a.recordExecution(ok, "outcome=" + r.get("outcome") + ", recovered=" + r.get("recovered") + ", verification=" + r.get("verification"),
                                Instant.parse((String) r.get("executed_at")));
                        audit.record(org, incident.getId(), null, ok ? "REMEDIATION_EXECUTED" : "REMEDIATION_FAILED",
                                Map.of("actionId", a.getId(), "action", a.getActionType() + " " + a.getTargetService(), "result", a.getResult()));
                    });
                }
                incident.recordFindings(rootCause, null);
                if ("resolved".equals(outcome)) {
                    incident.recordFindings(null, "Resolved by approved remediation: " + results.stream()
                            .map(r -> r.get("type") + " " + r.get("service")).toList() + ". " + rootCause);
                    transition(incident, IncidentStatus.RESOLVED, "Approved remediation executed and recovery verified", null);
                } else {
                    // No action proposed, all rejected, or the fix didn't work: a human decides what happens next.
                    transition(incident, IncidentStatus.AWAITING_APPROVAL, "Investigation finished (" + outcome + "); human review needed", null);
                }
                var details = findings(inv, report);
                details.put("outcome", Objects.toString(outcome, ""));
                audit.record(org, incident.getId(), null, "INVESTIGATION_COMPLETED", details);
            }
            case "FAILED" -> {
                transition(incident, IncidentStatus.FAILED, "Investigation failed", null);
                audit.record(org, incident.getId(), null, "INVESTIGATION_FAILED", Map.of("investigationId", inv.getId(),
                        "error", Objects.toString(remote.get("error"), "")));
            }
            case "CANCELLED" -> audit.record(org, incident.getId(), null, "INVESTIGATION_CANCELLED", Map.of("investigationId", inv.getId()));
            default -> { }
        }
    }

    private static Map<String, Object> findings(Investigation inv, Map<String, Object> report) {
        var details = new HashMap<String, Object>();
        details.put("investigationId", inv.getId());
        details.put("completionReason", Objects.toString(inv.getCompletionReason(), ""));
        details.put("tokensUsed", inv.getTokensUsed());
        if (report != null) {
            details.put("category", Objects.toString(report.get("category"), ""));
            details.put("rootCauseService", Objects.toString(report.get("root_cause_service"), ""));
            details.put("confidence", report.get("confidence"));
        }
        return details;
    }

    private void transition(Incident incident, IncidentStatus target, String reason, UUID userId) {
        if (incident.getStatus() != target && incident.getStatus().allowedNext().contains(target)) {
            statusChanges.save(incident.transitionTo(target, reason, userId));
        }
    }

    private Incident incident(CurrentUser user, UUID incidentId) {
        return incidents.findByIdAndOrganizationId(incidentId, user.organizationId())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Incident not found"));
    }

    private static int intOf(Object o) {
        return o instanceof Number n ? n.intValue() : 0;
    }
}
