package com.opspilot.incident;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "incidents")
public class Incident {

    @Id
    private UUID id;
    private UUID organizationId;
    private String title;
    private String description;
    @Enumerated(EnumType.STRING)
    private Severity severity;
    @Enumerated(EnumType.STRING)
    private IncidentStatus status;
    @JdbcTypeCode(SqlTypes.ARRAY)
    @Column(columnDefinition = "text[]")
    private List<String> affectedServices;
    private Instant startedAt;
    private Instant endedAt;
    private Instant detectedAt;
    private Instant resolvedAt;
    private String rootCause;
    private String resolutionSummary;
    private UUID simulationRunId;
    private UUID createdBy;
    private Instant createdAt;
    private Instant updatedAt;
    @Version
    private long version;

    protected Incident() {
    }

    Incident(UUID organizationId, String title, String description, Severity severity, List<String> affectedServices,
             Instant startedAt, Instant detectedAt, Instant endedAt, UUID simulationRunId, UUID createdBy) {
        this.id = UUID.randomUUID();
        this.organizationId = organizationId;
        this.title = title;
        this.description = description;
        this.severity = severity;
        this.status = IncidentStatus.OPEN;
        this.affectedServices = affectedServices;
        this.startedAt = startedAt;
        this.endedAt = endedAt;
        this.detectedAt = detectedAt;
        this.simulationRunId = simulationRunId;
        this.createdBy = createdBy;
        this.createdAt = Instant.now();
        this.updatedAt = this.createdAt;
    }

    /** Validates and applies a lifecycle transition, returning the audit record to persist. */
    public IncidentStatusChange transitionTo(IncidentStatus target, String reason, UUID userId) {
        if (!status.allowedNext().contains(target)) {
            throw new IllegalStateException("Cannot move incident from " + status + " to " + target);
        }
        var change = new IncidentStatusChange(id, status, target, reason, userId);
        status = target;
        updatedAt = Instant.now();
        if (target == IncidentStatus.RESOLVED) {
            resolvedAt = updatedAt;
            if (endedAt == null) {
                endedAt = updatedAt;
            }
        }
        return change;
    }

    public void recordFindings(String rootCause, String resolutionSummary) {
        if (rootCause != null) {
            this.rootCause = rootCause;
        }
        if (resolutionSummary != null) {
            this.resolutionSummary = resolutionSummary;
        }
        this.updatedAt = Instant.now();
    }

    void update(String title, String description, Severity severity, List<String> affectedServices,
                Instant startedAt, Instant endedAt) {
        this.title = title;
        this.description = description;
        this.severity = severity;
        this.affectedServices = affectedServices;
        this.startedAt = startedAt;
        this.endedAt = endedAt;
        this.updatedAt = Instant.now();
    }

    public UUID getId() { return id; }
    public UUID getOrganizationId() { return organizationId; }
    public String getTitle() { return title; }
    public String getDescription() { return description; }
    public Severity getSeverity() { return severity; }
    public IncidentStatus getStatus() { return status; }
    public List<String> getAffectedServices() { return affectedServices; }
    public Instant getStartedAt() { return startedAt; }
    public Instant getEndedAt() { return endedAt; }
    public Instant getDetectedAt() { return detectedAt; }
    public Instant getResolvedAt() { return resolvedAt; }
    public String getRootCause() { return rootCause; }
    public String getResolutionSummary() { return resolutionSummary; }
    public UUID getSimulationRunId() { return simulationRunId; }
    public UUID getCreatedBy() { return createdBy; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
    public long getVersion() { return version; }
}
