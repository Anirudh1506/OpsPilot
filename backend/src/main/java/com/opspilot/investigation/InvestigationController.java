package com.opspilot.investigation;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import com.opspilot.auth.CurrentUser;

@RestController
public class InvestigationController {

    public record StartRequest(@Min(5_000) @Max(500_000) Integer tokenBudget,
                               @Pattern(regexp = "none|flat|hierarchical|banyan") String memoryStrategy) {
    }

    public record DecisionRequest(@NotNull Boolean approved, @Size(max = 2_000) String reason) {
    }

    public record InvestigationResponse(UUID id, UUID incidentId, String status, int tokenBudget, String memoryStrategy, String provider,
                                        String completionReason, String outcome, int tokensUsed, int llmCalls, int toolCalls, String error,
                                        UUID startedBy, Instant createdAt, Instant updatedAt, Map<String, Object> progress) {

        static InvestigationResponse from(Investigation i, Map<String, Object> progress) {
            return new InvestigationResponse(i.getId(), i.getIncidentId(), i.getStatus(), i.getTokenBudget(), i.getMemoryStrategy(),
                    i.getProvider(), i.getCompletionReason(), i.getOutcome(), i.getTokensUsed(), i.getLlmCalls(), i.getToolCalls(),
                    i.getError(), i.getStartedBy(), i.getCreatedAt(), i.getUpdatedAt(), progress);
        }
    }

    public record ActionResponse(UUID id, UUID incidentId, UUID investigationId, String actionType, String targetService, String configKey,
                                 String configValue, String targetVersion, String rationale, String risk, List<String> evidenceIds,
                                 String status, UUID decidedBy, Instant decidedAt, String decisionReason, String result,
                                 Instant executedAt, Instant createdAt) {

        static ActionResponse from(RemediationAction a) {
            return new ActionResponse(a.getId(), a.getIncidentId(), a.getInvestigationId(), a.getActionType(), a.getTargetService(),
                    a.getConfigKey(), a.getConfigValue(), a.getTargetVersion(), a.getRationale(), a.getRisk(), a.getEvidenceIds(),
                    a.getStatus(), a.getDecidedBy(), a.getDecidedAt(), a.getDecisionReason(), a.getResult(), a.getExecutedAt(),
                    a.getCreatedAt());
        }
    }

    private final InvestigationService service;

    public InvestigationController(InvestigationService service) {
        this.service = service;
    }

    /** 202 with a new investigation, or 200 with the incident's already-active one (idempotent). */
    @PostMapping("/api/incidents/{id}/investigations")
    public ResponseEntity<InvestigationResponse> start(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                                       @Valid @RequestBody StartRequest request) {
        var started = service.start(CurrentUser.from(jwt), id, request.tokenBudget() == null ? 60_000 : request.tokenBudget(),
                request.memoryStrategy() == null ? "banyan" : request.memoryStrategy());
        return ResponseEntity.status(started.created() ? HttpStatus.ACCEPTED : HttpStatus.OK)
                .body(InvestigationResponse.from(started.investigation(), Map.of()));
    }

    @GetMapping("/api/incidents/{id}/investigation")
    public InvestigationResponse latest(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        var view = service.latest(CurrentUser.from(jwt), id);
        return InvestigationResponse.from(view.investigation(), view.progress());
    }

    @GetMapping("/api/incidents/{id}/investigations")
    public List<InvestigationResponse> history(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.history(CurrentUser.from(jwt), id).stream().map(i -> InvestigationResponse.from(i, Map.of())).toList();
    }

    @GetMapping("/api/incidents/{id}/actions")
    public List<ActionResponse> actions(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.actions(CurrentUser.from(jwt), id).stream().map(ActionResponse::from).toList();
    }

    @PostMapping("/api/incidents/{id}/actions/{actionId}/decision")
    public ActionResponse decide(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id, @PathVariable UUID actionId,
                                 @Valid @RequestBody DecisionRequest request) {
        return ActionResponse.from(service.decide(CurrentUser.from(jwt), id, actionId, request.approved(), request.reason()));
    }

    @GetMapping("/api/approvals")
    public List<ActionResponse> pending(@AuthenticationPrincipal Jwt jwt) {
        return service.pendingApprovals(CurrentUser.from(jwt)).stream().map(ActionResponse::from).toList();
    }
}
