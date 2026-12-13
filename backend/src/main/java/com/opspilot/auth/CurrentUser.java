package com.opspilot.auth;

import java.util.UUID;

import org.springframework.security.oauth2.jwt.Jwt;

/** The authenticated caller, read from the verified JWT. Every tenant-scoped query uses organizationId from here. */
public record CurrentUser(UUID userId, UUID organizationId, String role) {

    public static CurrentUser from(Jwt jwt) {
        return new CurrentUser(UUID.fromString(jwt.getSubject()), UUID.fromString(jwt.getClaimAsString("org")),
                jwt.getClaimAsString("role"));
    }
}
