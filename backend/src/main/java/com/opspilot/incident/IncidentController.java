package com.opspilot.incident;

import java.util.List;
import java.util.UUID;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.opspilot.auth.CurrentUser;
import com.opspilot.investigation.InvestigationService;
import com.opspilot.incident.IncidentDtos.CreateFromScenarioRequest;
import com.opspilot.incident.IncidentDtos.CreateIncidentRequest;
import com.opspilot.incident.IncidentDtos.IncidentResponse;
import com.opspilot.incident.IncidentDtos.PageResponse;
import com.opspilot.incident.IncidentDtos.StatusChangeResponse;
import com.opspilot.incident.IncidentDtos.TransitionRequest;
import com.opspilot.incident.IncidentDtos.UpdateIncidentRequest;

@RestController
@RequestMapping("/api/incidents")
public class IncidentController {

    private final IncidentService service;
    private final InvestigationService investigations;

    public IncidentController(IncidentService service, InvestigationService investigations) {
        this.service = service;
        this.investigations = investigations;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public IncidentResponse create(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody CreateIncidentRequest request) {
        return IncidentResponse.from(service.create(CurrentUser.from(jwt), request));
    }

    @PostMapping("/from-scenario")
    @ResponseStatus(HttpStatus.CREATED)
    public IncidentResponse createFromScenario(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody CreateFromScenarioRequest request) {
        return IncidentResponse.from(service.createFromScenario(CurrentUser.from(jwt), request.scenarioId()));
    }

    @GetMapping
    public PageResponse<IncidentResponse> list(@AuthenticationPrincipal Jwt jwt,
                                               @RequestParam(required = false) IncidentStatus status,
                                               @RequestParam(defaultValue = "0") @Min(0) int page,
                                               @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        var result = service.list(CurrentUser.from(jwt), status, page, size);
        return new PageResponse<>(result.map(IncidentResponse::from).getContent(), page, size, result.getTotalElements());
    }

    @GetMapping("/{id}")
    public IncidentResponse get(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return IncidentResponse.from(service.get(CurrentUser.from(jwt), id));
    }

    @PatchMapping("/{id}")
    public IncidentResponse update(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                   @Valid @RequestBody UpdateIncidentRequest request) {
        return IncidentResponse.from(service.update(CurrentUser.from(jwt), id, request));
    }

    @PostMapping("/{id}/transitions")
    public IncidentResponse transition(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id,
                                       @Valid @RequestBody TransitionRequest request) {
        var user = CurrentUser.from(jwt);
        var incident = service.transition(user, id, request.targetStatus(), request.reason());
        if (request.targetStatus() == IncidentStatus.CANCELLED) {
            investigations.cancelActive(user, id);
        }
        return IncidentResponse.from(incident);
    }

    @GetMapping("/{id}/history")
    public List<StatusChangeResponse> history(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.history(CurrentUser.from(jwt), id).stream().map(StatusChangeResponse::from).toList();
    }
}
