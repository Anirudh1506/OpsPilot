package com.opspilot.incident;

import static com.opspilot.incident.IncidentStatus.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.Test;

class IncidentStatusTest {

    @Test
    void transitionTable() {
        assertThat(OPEN.allowedNext()).containsExactlyInAnyOrder(INVESTIGATING, CANCELLED);
        assertThat(INVESTIGATING.allowedNext()).containsExactlyInAnyOrder(AWAITING_APPROVAL, RESOLVED, FAILED, CANCELLED);
        assertThat(AWAITING_APPROVAL.allowedNext()).containsExactlyInAnyOrder(INVESTIGATING, RESOLVED, CANCELLED);
        assertThat(FAILED.allowedNext()).containsExactlyInAnyOrder(INVESTIGATING, CANCELLED);
        assertThat(RESOLVED.isTerminal()).isTrue();
        assertThat(CANCELLED.isTerminal()).isTrue();
        assertThat(OPEN.isTerminal()).isFalse();
    }

    @Test
    void incidentRejectsInvalidTransitionAndRecordsValidOnes() {
        var user = UUID.randomUUID();
        var incident = new Incident(UUID.randomUUID(), "t", "", Severity.SEV2, List.of("payment-api"), Instant.now(), Instant.now(), null, null, user);
        assertThatThrownBy(() -> incident.transitionTo(RESOLVED, null, user)).isInstanceOf(IllegalStateException.class);
        assertThat(incident.getStatus()).isEqualTo(OPEN);

        var change = incident.transitionTo(INVESTIGATING, "start", user);
        assertThat(change.getFromStatus()).isEqualTo(OPEN);
        assertThat(change.getToStatus()).isEqualTo(INVESTIGATING);
        assertThat(incident.getStatus()).isEqualTo(INVESTIGATING);
    }
}
