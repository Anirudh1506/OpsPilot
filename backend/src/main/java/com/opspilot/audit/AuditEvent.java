package com.opspilot.audit;

import java.time.Instant;
import java.util.UUID;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "audit_events")
public class AuditEvent {

    @Id
    private UUID id;
    private UUID organizationId;
    private UUID incidentId;
    private UUID actorId;
    private String action;
    private String details;
    private Instant createdAt;

    protected AuditEvent() {
    }

    AuditEvent(UUID organizationId, UUID incidentId, UUID actorId, String action, String details) {
        this.id = UUID.randomUUID();
        this.organizationId = organizationId;
        this.incidentId = incidentId;
        this.actorId = actorId;
        this.action = action;
        this.details = details;
        this.createdAt = Instant.now();
    }

    public UUID getId() { return id; }
    public UUID getOrganizationId() { return organizationId; }
    public UUID getIncidentId() { return incidentId; }
    public UUID getActorId() { return actorId; }
    public String getAction() { return action; }
    public String getDetails() { return details; }
    public Instant getCreatedAt() { return createdAt; }
}
