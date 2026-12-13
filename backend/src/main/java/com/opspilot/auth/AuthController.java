package com.opspilot.auth;

import java.time.Instant;
import java.util.Locale;
import java.util.UUID;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.opspilot.organization.Organization;
import com.opspilot.organization.OrganizationRepository;
import com.opspilot.user.AppUser;
import com.opspilot.user.Role;
import com.opspilot.user.UserRepository;
import com.opspilot.user.UserResponse;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    public record RegisterRequest(@NotBlank @Size(max = 200) String organizationName,
                                  @NotBlank @Email @Size(max = 320) String email,
                                  @NotBlank @Size(max = 200) String displayName,
                                  @NotBlank @Size(min = 12, max = 72) String password) {
    }

    public record LoginRequest(@NotBlank String email, @NotBlank String password) {
    }

    public record AuthResponse(String token, Instant expiresAt, UserResponse user) {
    }

    private final OrganizationRepository organizations;
    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;
    private final TokenService tokens;
    // Compared against when the email is unknown, so both failure paths cost one bcrypt check.
    private final String dummyHash;

    public AuthController(OrganizationRepository organizations, UserRepository users, PasswordEncoder passwordEncoder,
                          TokenService tokens) {
        this.organizations = organizations;
        this.users = users;
        this.passwordEncoder = passwordEncoder;
        this.tokens = tokens;
        this.dummyHash = passwordEncoder.encode(UUID.randomUUID().toString());
    }

    /** Creates a new organization with the caller as its first ADMIN. */
    @PostMapping("/register")
    @ResponseStatus(HttpStatus.CREATED)
    @Transactional
    public AuthResponse register(@Valid @RequestBody RegisterRequest request) {
        var email = request.email().trim().toLowerCase(Locale.ROOT);
        if (users.existsByEmail(email)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Email already registered");
        }
        var org = organizations.save(new Organization(request.organizationName().trim()));
        var user = users.save(new AppUser(org.getId(), email, request.displayName().trim(),
                passwordEncoder.encode(request.password()), Role.ADMIN));
        return respond(user);
    }

    @PostMapping("/login")
    public AuthResponse login(@Valid @RequestBody LoginRequest request) {
        var user = users.findByEmail(request.email().trim().toLowerCase(Locale.ROOT));
        var hash = user.map(AppUser::getPasswordHash).orElse(dummyHash);
        if (!passwordEncoder.matches(request.password(), hash) || user.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid email or password");
        }
        return respond(user.get());
    }

    @GetMapping("/me")
    public UserResponse me(@AuthenticationPrincipal Jwt jwt) {
        return users.findById(CurrentUser.from(jwt).userId()).map(UserResponse::from)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED));
    }

    private AuthResponse respond(AppUser user) {
        var issued = tokens.issue(user);
        return new AuthResponse(issued.token(), issued.expiresAt(), UserResponse.from(user));
    }
}
