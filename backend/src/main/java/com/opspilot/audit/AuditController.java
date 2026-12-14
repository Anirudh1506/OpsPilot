package com.opspilot.audit;

import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.UUID;

import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import com.opspilot.auth.CurrentUser;
import com.opspilot.user.UserRepository;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

@RestController
public class AuditController {

    public record AuditResponse(UUID id, String action, UUID actorId, String actorName, JsonNode details, Instant createdAt) {
    }

    private final AuditEventRepository events;
    private final UserRepository users;
    private final JsonMapper json;

    public AuditController(AuditEventRepository events, UserRepository users, JsonMapper json) {
        this.events = events;
        this.users = users;
        this.json = json;
    }

    @GetMapping("/api/incidents/{id}/audit")
    @Transactional(readOnly = true)
    public List<AuditResponse> forIncident(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        var list = events.findByIncidentIdAndOrganizationIdOrderByCreatedAtAsc(id, CurrentUser.from(jwt).organizationId());
        var names = new HashMap<UUID, String>();
        users.findAllById(list.stream().map(AuditEvent::getActorId).filter(a -> a != null).distinct().toList())
                .forEach(u -> names.put(u.getId(), u.getDisplayName()));
        return list.stream().map(e -> new AuditResponse(e.getId(), e.getAction(), e.getActorId(),
                e.getActorId() == null ? "OpsPilot (system)" : names.get(e.getActorId()), json.readTree(e.getDetails()), e.getCreatedAt())).toList();
    }
}
