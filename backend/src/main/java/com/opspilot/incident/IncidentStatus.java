package com.opspilot.incident;

import java.util.EnumSet;
import java.util.Set;

/** Incident lifecycle. The only place allowed transitions are defined. */
public enum IncidentStatus {
    OPEN, INVESTIGATING, AWAITING_APPROVAL, RESOLVED, FAILED, CANCELLED;

    public Set<IncidentStatus> allowedNext() {
        return switch (this) {
            case OPEN -> EnumSet.of(INVESTIGATING, CANCELLED);
            case INVESTIGATING -> EnumSet.of(AWAITING_APPROVAL, RESOLVED, FAILED, CANCELLED);
            // A rejected recommendation sends the investigation back for more evidence; a human can also resolve directly.
            case AWAITING_APPROVAL -> EnumSet.of(INVESTIGATING, RESOLVED, CANCELLED);
            // A failed investigation can be retried.
            case FAILED -> EnumSet.of(INVESTIGATING, CANCELLED);
            case RESOLVED, CANCELLED -> EnumSet.noneOf(IncidentStatus.class);
        };
    }

    public boolean isTerminal() {
        return allowedNext().isEmpty();
    }
}
