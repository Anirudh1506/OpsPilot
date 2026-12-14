package com.opspilot.investigation;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/** A remediation an investigation proposed. Nothing runs until an ADMIN approves it. */
@Entity
@Table(name = "remediation_actions")
public class RemediationAction {

    @Id
    private UUID id;
    private UUID organizationId;
    private UUID incidentId;
    private UUID investigationId;
    private String actionType;
    private String targetService;
    private String configKey;
    private String configValue;
    private String targetVersion;
    private String rationale;
    private String risk;
    @JdbcTypeCode(SqlTypes.ARRAY)
    @Column(columnDefinition = "text[]")
    private List<String> evidenceIds;
    private String status;
    private UUID decidedBy;
    private Instant decidedAt;
    private String decisionReason;
    private String result;
    private Instant executedAt;
    private Instant createdAt;
    @Version
    private long version;

    protected RemediationAction() {
    }

    RemediationAction(UUID id, UUID organizationId, UUID incidentId, UUID investigationId, String actionType, String targetService,
                      String configKey, String configValue, String targetVersion, String rationale, String risk, List<String> evidenceIds) {
        this.id = id;
        this.organizationId = organizationId;
        this.incidentId = incidentId;
        this.investigationId = investigationId;
        this.actionType = actionType;
        this.targetService = targetService;
        this.configKey = configKey;
        this.configValue = configValue;
        this.targetVersion = targetVersion;
        this.rationale = rationale;
        this.risk = risk;
        this.evidenceIds = evidenceIds;
        this.status = "PENDING";
        this.createdAt = Instant.now();
    }

    void decide(boolean approved, UUID userId, String reason) {
        if (!"PENDING".equals(status)) {
            throw new IllegalStateException("Action already " + status);
        }
        status = approved ? "APPROVED" : "REJECTED";
        decidedBy = userId;
        decidedAt = Instant.now();
        decisionReason = reason;
    }

    void recordExecution(boolean succeeded, String result, Instant executedAt) {
        status = succeeded ? "EXECUTED" : "FAILED";
        this.result = result;
        this.executedAt = executedAt;
    }

    public UUID getId() { return id; }
    public UUID getOrganizationId() { return organizationId; }
    public UUID getIncidentId() { return incidentId; }
    public UUID getInvestigationId() { return investigationId; }
    public String getActionType() { return actionType; }
    public String getTargetService() { return targetService; }
    public String getConfigKey() { return configKey; }
    public String getConfigValue() { return configValue; }
    public String getTargetVersion() { return targetVersion; }
    public String getRationale() { return rationale; }
    public String getRisk() { return risk; }
    public List<String> getEvidenceIds() { return evidenceIds; }
    public String getStatus() { return status; }
    public UUID getDecidedBy() { return decidedBy; }
    public Instant getDecidedAt() { return decidedAt; }
    public String getDecisionReason() { return decisionReason; }
    public String getResult() { return result; }
    public Instant getExecutedAt() { return executedAt; }
    public Instant getCreatedAt() { return createdAt; }
}
