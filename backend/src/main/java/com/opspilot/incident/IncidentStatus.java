package com.opspilot.incident;

import java.util.EnumSet;
import java.util.Set;

/** Incident lifecycle. The only place allowed transitions are defined. */
public enum IncidentStatus {
    OPEN, INVESTIGATING, AWAITING_APPROVAL, COMPLETED, FAILED, CANCELLED;

    public Set<IncidentStatus> allowedNext() {
        return switch (this) {
            case OPEN -> EnumSet.of(INVESTIGATING, CANCELLED);
            case INVESTIGATING -> EnumSet.of(AWAITING_APPROVAL, COMPLETED, FAILED, CANCELLED);
            // A rejected recommendation sends the investigation back for more evidence.
            case AWAITING_APPROVAL -> EnumSet.of(INVESTIGATING, COMPLETED, CANCELLED);
            // A failed investigation can be retried.
            case FAILED -> EnumSet.of(INVESTIGATING, CANCELLED);
            case COMPLETED, CANCELLED -> EnumSet.noneOf(IncidentStatus.class);
        };
    }

    public boolean isTerminal() {
        return allowedNext().isEmpty();
    }
}
