package com.opspilot.audit;

import java.util.Map;
import java.util.UUID;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import tools.jackson.databind.json.JsonMapper;

/** Append-only audit trail. Joins the caller's transaction, so an audited change and its record commit together. */
@Service
public class AuditService {

    private final AuditEventRepository events;
    private final JsonMapper json;

    public AuditService(AuditEventRepository events, JsonMapper json) {
        this.events = events;
        this.json = json;
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void record(UUID organizationId, UUID incidentId, UUID actorId, String action, Map<String, ?> details) {
        events.save(new AuditEvent(organizationId, incidentId, actorId, action, json.writeValueAsString(details)));
    }
}
