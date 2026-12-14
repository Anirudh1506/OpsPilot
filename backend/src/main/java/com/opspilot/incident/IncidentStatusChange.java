package com.opspilot.incident;

import java.time.Instant;
import java.util.UUID;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "incident_status_changes")
public class IncidentStatusChange {

    @Id
    private UUID id;
    private UUID incidentId;
    @Enumerated(EnumType.STRING)
    private IncidentStatus fromStatus;
    @Enumerated(EnumType.STRING)
    private IncidentStatus toStatus;
    private String reason;
    private UUID changedBy;
    private Instant changedAt;

    protected IncidentStatusChange() {
    }

    public IncidentStatusChange(UUID incidentId, IncidentStatus from, IncidentStatus to, String reason, UUID changedBy) {
        this.id = UUID.randomUUID();
        this.incidentId = incidentId;
        this.fromStatus = from;
        this.toStatus = to;
        this.reason = reason;
        this.changedBy = changedBy;
        this.changedAt = Instant.now();
    }

    public UUID getId() { return id; }
    public IncidentStatus getFromStatus() { return fromStatus; }
    public IncidentStatus getToStatus() { return toStatus; }
    public String getReason() { return reason; }
    public UUID getChangedBy() { return changedBy; }
    public Instant getChangedAt() { return changedAt; }
}
