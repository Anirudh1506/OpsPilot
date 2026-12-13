package com.opspilot.user;

import java.time.Instant;
import java.util.UUID;

public record UserResponse(UUID id, UUID organizationId, String email, String displayName, Role role, Instant createdAt) {

    public static UserResponse from(AppUser u) {
        return new UserResponse(u.getId(), u.getOrganizationId(), u.getEmail(), u.getDisplayName(), u.getRole(), u.getCreatedAt());
    }
}
