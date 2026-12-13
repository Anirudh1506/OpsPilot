package com.opspilot.incident;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import com.opspilot.aiservice.AiServiceClient;
import com.opspilot.auth.CurrentUser;
import com.opspilot.incident.IncidentDtos.CreateIncidentRequest;
import com.opspilot.incident.IncidentDtos.UpdateIncidentRequest;

@Service
public class IncidentService {

    // Clock skew tolerance for "not in the future" checks.
    private static final Duration SKEW = Duration.ofMinutes(5);

    private final IncidentRepository incidents;
    private final IncidentStatusChangeRepository statusChanges;
    private final AiServiceClient aiService;

    public IncidentService(IncidentRepository incidents, IncidentStatusChangeRepository statusChanges,
                           AiServiceClient aiService) {
        this.incidents = incidents;
        this.statusChanges = statusChanges;
        this.aiService = aiService;
    }

    @Transactional
    public Incident create(CurrentUser user, CreateIncidentRequest r) {
        validateTimeRange(r.startedAt(), r.endedAt());
        var incident = new Incident(user.organizationId(), r.title().trim(), r.description() == null ? "" : r.description(),
                r.severity(), List.copyOf(r.affectedServices()), r.startedAt(), r.endedAt(), null, user.userId());
        return persistNew(incident, user);
    }

    /**
     * Starts a simulator scenario for the caller's organization and opens the incident it produces.
     * The remote call happens before the transaction: a DB failure afterwards leaves an orphan run,
     * which is harmless (it only adds simulated telemetry), whereas holding a transaction open across HTTP is not.
     */
    public Incident createFromScenario(CurrentUser user, String scenarioId) {
        var run = aiService.createSimulationRun(user.organizationId(), scenarioId);
        var s = run.incident();
        var incident = new Incident(user.organizationId(), s.title(), s.description(), Severity.valueOf(s.severity()),
                List.copyOf(s.affectedServices()), s.startedAt(), null, run.id(), user.userId());
        return persistNew(incident, user);
    }

    @Transactional(readOnly = true)
    public Incident get(CurrentUser user, UUID id) {
        // 404, not 403, for other tenants' incidents: don't reveal that the id exists.
        return incidents.findByIdAndOrganizationId(id, user.organizationId())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Incident not found"));
    }

    @Transactional(readOnly = true)
    public Page<Incident> list(CurrentUser user, IncidentStatus status, int page, int size) {
        var pageable = PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt"));
        return status == null
                ? incidents.findByOrganizationId(user.organizationId(), pageable)
                : incidents.findByOrganizationIdAndStatus(user.organizationId(), status, pageable);
    }

    @Transactional
    public Incident update(CurrentUser user, UUID id, UpdateIncidentRequest r) {
        var incident = get(user, id);
        if (incident.getStatus().isTerminal()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Incident is " + incident.getStatus() + " and can no longer be edited");
        }
        var startedAt = r.startedAt() != null ? r.startedAt() : incident.getStartedAt();
        var endedAt = r.endedAt() != null ? r.endedAt() : incident.getEndedAt();
        validateTimeRange(startedAt, endedAt);
        incident.update(
                r.title() != null ? r.title().trim() : incident.getTitle(),
                r.description() != null ? r.description() : incident.getDescription(),
                r.severity() != null ? r.severity() : incident.getSeverity(),
                r.affectedServices() != null ? List.copyOf(r.affectedServices()) : incident.getAffectedServices(),
                startedAt, endedAt);
        return incident;
    }

    @Transactional
    public Incident transition(CurrentUser user, UUID id, IncidentStatus target, String reason) {
        var incident = get(user, id);
        try {
            statusChanges.save(incident.transitionTo(target, reason, user.userId()));
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        }
        return incident;
    }

    @Transactional(readOnly = true)
    public List<IncidentStatusChange> history(CurrentUser user, UUID id) {
        get(user, id); // tenant check
        return statusChanges.findByIncidentIdOrderByChangedAtAsc(id);
    }

    private Incident persistNew(Incident incident, CurrentUser user) {
        incidents.save(incident);
        statusChanges.save(new IncidentStatusChange(incident.getId(), null, IncidentStatus.OPEN, "Incident created", user.userId()));
        return incident;
    }

    private static void validateTimeRange(Instant startedAt, Instant endedAt) {
        if (startedAt.isAfter(Instant.now().plus(SKEW))) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "startedAt cannot be in the future");
        }
        if (endedAt != null && endedAt.isBefore(startedAt)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "endedAt must not be before startedAt");
        }
    }
}
