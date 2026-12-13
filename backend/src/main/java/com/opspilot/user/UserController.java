package com.opspilot.user;

import java.util.List;
import java.util.Locale;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.opspilot.auth.CurrentUser;

/** Members of the caller's organization. Creating users is ADMIN-only (enforced in SecurityConfig). */
@RestController
@RequestMapping("/api/users")
public class UserController {

    public record CreateUserRequest(@NotBlank @Email @Size(max = 320) String email,
                                    @NotBlank @Size(max = 200) String displayName,
                                    @NotBlank @Size(min = 12, max = 72) String password,
                                    @NotNull Role role) {
    }

    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;

    public UserController(UserRepository users, PasswordEncoder passwordEncoder) {
        this.users = users;
        this.passwordEncoder = passwordEncoder;
    }

    @GetMapping
    public List<UserResponse> list(@AuthenticationPrincipal Jwt jwt) {
        return users.findAllByOrganizationIdOrderByCreatedAt(CurrentUser.from(jwt).organizationId()).stream()
                .map(UserResponse::from).toList();
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public UserResponse create(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody CreateUserRequest request) {
        var email = request.email().trim().toLowerCase(Locale.ROOT);
        if (users.existsByEmail(email)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Email already registered");
        }
        var user = new AppUser(CurrentUser.from(jwt).organizationId(), email, request.displayName().trim(),
                passwordEncoder.encode(request.password()), request.role());
        return UserResponse.from(users.save(user));
    }
}
