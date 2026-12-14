package com.opspilot.incident;

import java.time.Instant;
import java.util.List;
import java.util.Set;
import java.util.UUID;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Request and response contracts for /api/incidents. See API_CONTRACTS.md. */
public final class IncidentDtos {

    private IncidentDtos() {
    }

    public record CreateIncidentRequest(
            @NotBlank @Size(max = 200) String title,
            @Size(max = 10_000) String description,
            @NotNull Severity severity,
            @NotEmpty @Size(max = 20) List<@Pattern(regexp = "[a-z0-9][a-z0-9-]{0,62}") String> affectedServices,
            @NotNull Instant startedAt,
            Instant detectedAt,
            Instant endedAt) {
    }

    /** Partial update: null fields are left unchanged. */
    public record UpdateIncidentRequest(
            @Size(min = 1, max = 200) String title,
            @Size(max = 10_000) String description,
            Severity severity,
            @Size(min = 1, max = 20) List<@Pattern(regexp = "[a-z0-9][a-z0-9-]{0,62}") String> affectedServices,
            Instant startedAt,
            Instant endedAt) {
    }

    public record TransitionRequest(@NotNull IncidentStatus targetStatus, @Size(max = 2_000) String reason) {
    }

    public record CreateFromScenarioRequest(@NotBlank @Pattern(regexp = "[a-z0-9-]{1,64}") String scenarioId) {
    }

    public record IncidentResponse(UUID id, String title, String description, Severity severity, IncidentStatus status,
                                   Set<IncidentStatus> allowedTransitions, List<String> affectedServices,
                                   Instant startedAt, Instant detectedAt, Instant endedAt, Instant resolvedAt,
                                   String rootCause, String resolutionSummary, UUID simulationRunId, UUID createdBy,
                                   Instant createdAt, Instant updatedAt) {

        public static IncidentResponse from(Incident i) {
            return new IncidentResponse(i.getId(), i.getTitle(), i.getDescription(), i.getSeverity(), i.getStatus(),
                    i.getStatus().allowedNext(), i.getAffectedServices(), i.getStartedAt(), i.getDetectedAt(), i.getEndedAt(),
                    i.getResolvedAt(), i.getRootCause(), i.getResolutionSummary(),
                    i.getSimulationRunId(), i.getCreatedBy(), i.getCreatedAt(), i.getUpdatedAt());
        }
    }

    public record StatusChangeResponse(UUID id, IncidentStatus fromStatus, IncidentStatus toStatus, String reason,
                                       UUID changedBy, Instant changedAt) {

        static StatusChangeResponse from(IncidentStatusChange c) {
            return new StatusChangeResponse(c.getId(), c.getFromStatus(), c.getToStatus(), c.getReason(),
                    c.getChangedBy(), c.getChangedAt());
        }
    }

    public record PageResponse<T>(List<T> items, int page, int size, long totalItems) {
    }
}
