package com.opspilot.aiservice;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.server.ResponseStatusException;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.opspilot.common.CorrelationIdFilter;

/** Internal HTTP client for the Python AI service. The single place Spring talks to Python. */
@Component
public class AiServiceClient {

    public record SuggestedIncident(String title, String description, String severity,
                                    @JsonProperty("affected_services") List<String> affectedServices,
                                    @JsonProperty("started_at") Instant startedAt) {
    }

    public record SimulationRun(UUID id, @JsonProperty("scenario_id") String scenarioId,
                                @JsonProperty("onset_at") Instant onsetAt, SuggestedIncident incident) {
    }

    private final RestClient restClient;

    public AiServiceClient(RestClient.Builder builder, @Value("${opspilot.ai-service.base-url}") String baseUrl,
                           @Value("${opspilot.ai-service.token}") String token) {
        // Timeouts come from spring.http.clients.* so tests can swap the request factory.
        this.restClient = builder.baseUrl(baseUrl)
                .defaultHeader("X-Internal-Token", token)
                .requestInterceptor((request, body, execution) -> {
                    var correlationId = MDC.get(CorrelationIdFilter.MDC_KEY);
                    if (correlationId != null) {
                        request.getHeaders().set(CorrelationIdFilter.HEADER, correlationId);
                    }
                    return execution.execute(request, body);
                })
                .build();
    }

    public Map<String, Object> health() {
        return restClient.get().uri("/health").retrieve().body(new ParameterizedTypeReference<>() {});
    }

    public List<Map<String, Object>> listScenarios() {
        return call(() -> restClient.get().uri("/internal/simulator/scenarios").retrieve()
                .body(new ParameterizedTypeReference<List<Map<String, Object>>>() {}));
    }

    public SimulationRun createSimulationRun(UUID organizationId, String scenarioId) {
        try {
            return call(() -> restClient.post().uri("/internal/simulator/runs")
                    .body(Map.of("organization_id", organizationId, "scenario_id", scenarioId))
                    .retrieve().body(SimulationRun.class));
        } catch (HttpClientErrorException.NotFound e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown scenario: " + scenarioId);
        }
    }

    public Map<String, Object> startInvestigation(UUID organizationId, Map<String, Object> incident, int tokenBudget, String memoryStrategy) {
        try {
            return call(() -> restClient.post().uri("/internal/investigations")
                    .body(Map.of("organization_id", organizationId, "incident", incident, "token_budget", tokenBudget,
                            "memory_strategy", memoryStrategy))
                    .retrieve().body(MAP));
        } catch (ResponseStatusException e) {
            if (e.getCause() instanceof HttpClientErrorException.UnprocessableContent) {
                // The incident itself is out of scope (e.g. a service outside the simulated estate), not a contract bug.
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                        "The AI service can't investigate this incident: affected services must be simulated services", e);
            }
            throw e;
        }
    }

    public Map<String, Object> getInvestigation(UUID investigationId, UUID organizationId) {
        return call(() -> restClient.get().uri("/internal/investigations/{id}?organization_id={org}", investigationId, organizationId)
                .retrieve().body(MAP));
    }

    /** decisions: [{action_id, approved, decided_by, reason}]. Returns false if the AI service had already resumed (409). */
    public boolean submitDecisions(UUID investigationId, UUID organizationId, List<Map<String, Object>> decisions) {
        try {
            call(() -> restClient.post().uri("/internal/investigations/{id}/decisions", investigationId)
                    .body(Map.of("organization_id", organizationId, "decisions", decisions)).retrieve().toBodilessEntity());
            return true;
        } catch (ResponseStatusException e) {
            if (e.getCause() instanceof HttpClientErrorException.Conflict) {
                return false;
            }
            throw e;
        }
    }

    public void cancelInvestigation(UUID investigationId, UUID organizationId) {
        try {
            call(() -> restClient.post().uri("/internal/investigations/{id}/cancel?organization_id={org}", investigationId, organizationId)
                    .retrieve().toBodilessEntity());
        } catch (ResponseStatusException e) {
            if (!(e.getCause() instanceof HttpClientErrorException.Conflict)) {
                throw e;  // 409: already finished, nothing to cancel
            }
        }
    }

    public Map<String, Object> config() {
        return call(() -> restClient.get().uri("/internal/config").retrieve().body(MAP));
    }

    private static final ParameterizedTypeReference<Map<String, Object>> MAP = new ParameterizedTypeReference<>() {};

    /**
     * Unreachable or 5xx -> 503 (dependency down). Any other 4xx -> 502: our two services disagree on the
     * contract, which is a bug, not an outage. 404 passes through for callers that give it a meaning.
     */
    private static <T> T call(java.util.function.Supplier<T> request) {
        try {
            return request.get();
        } catch (HttpClientErrorException.NotFound e) {
            throw e;
        } catch (HttpClientErrorException e) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "AI service rejected the request", e);
        } catch (RestClientException e) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "AI service unavailable", e);
        }
    }
}
