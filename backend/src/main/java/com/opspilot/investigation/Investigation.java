package com.opspilot.investigation;

import java.time.Instant;
import java.util.Set;
import java.util.UUID;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/** Spring's record of an AI investigation: who started it, its budget, and a summary synced from the AI service. */
@Entity
@Table(name = "investigations")
public class Investigation {

    public static final Set<String> ACTIVE = Set.of("QUEUED", "RUNNING", "AWAITING_APPROVAL");

    @Id
    private UUID id;
    private UUID organizationId;
    private UUID incidentId;
    private String status;
    private int tokenBudget;
    private String memoryStrategy;
    private String provider;
    private String completionReason;
    private String outcome;
    private int tokensUsed;
    private int llmCalls;
    private int toolCalls;
    private String error;
    private UUID startedBy;
    private Instant createdAt;
    private Instant updatedAt;
    @Version
    private long version;

    protected Investigation() {
    }

    Investigation(UUID id, UUID organizationId, UUID incidentId, int tokenBudget, String memoryStrategy, String provider, UUID startedBy) {
        this.id = id;
        this.organizationId = organizationId;
        this.incidentId = incidentId;
        this.status = "QUEUED";
        this.tokenBudget = tokenBudget;
        this.memoryStrategy = memoryStrategy;
        this.provider = provider;
        this.startedBy = startedBy;
        this.createdAt = Instant.now();
        this.updatedAt = createdAt;
    }

    /** Returns true if the status changed. */
    boolean sync(String status, String completionReason, String outcome, int tokensUsed, int llmCalls, int toolCalls, String error) {
        boolean changed = !status.equals(this.status) || (outcome != null && !outcome.equals(this.outcome));
        this.status = status;
        this.completionReason = completionReason;
        this.outcome = outcome;
        this.tokensUsed = tokensUsed;
        this.llmCalls = llmCalls;
        this.toolCalls = toolCalls;
        this.error = error;
        this.updatedAt = Instant.now();
        return changed;
    }

    boolean isActive() {
        return ACTIVE.contains(status);
    }

    public UUID getId() { return id; }
    public UUID getOrganizationId() { return organizationId; }
    public UUID getIncidentId() { return incidentId; }
    public String getStatus() { return status; }
    public int getTokenBudget() { return tokenBudget; }
    public String getMemoryStrategy() { return memoryStrategy; }
    public String getProvider() { return provider; }
    public String getCompletionReason() { return completionReason; }
    public String getOutcome() { return outcome; }
    public int getTokensUsed() { return tokensUsed; }
    public int getLlmCalls() { return llmCalls; }
    public int getToolCalls() { return toolCalls; }
    public String getError() { return error; }
    public UUID getStartedBy() { return startedBy; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
