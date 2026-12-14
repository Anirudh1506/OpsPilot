package com.opspilot.aiservice;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import org.springframework.web.server.ResponseStatusException;

class AiServiceClientTest {

    private MockRestServiceServer server;
    private AiServiceClient client;
    private final UUID org = UUID.fromString("5f0c3c1e-6a43-4c1e-9d8e-3f6f0a1b2c3d");

    @BeforeEach
    void setUp() {
        var builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        client = new AiServiceClient(builder, "http://ai", "secret");
    }

    @Test
    void createRunSendsContractBodyTokenAndCorrelationId() {
        MDC.put("correlationId", "cid-1");
        try {
            server.expect(requestTo("http://ai/internal/simulator/runs"))
                    .andExpect(header("X-Internal-Token", "secret"))
                    .andExpect(header("X-Correlation-ID", "cid-1"))
                    .andExpect(content().json("{\"organization_id\":\"" + org + "\",\"scenario_id\":\"slow-queries\"}", true))
                    .andRespond(withSuccess("""
                            {"id":"11111111-1111-1111-1111-111111111111","scenario_id":"slow-queries","onset_at":"2026-01-15T10:00:00Z",
                             "incident":{"title":"t","description":"d","severity":"SEV2","affected_services":["order-service"],
                                         "started_at":"2026-01-15T10:04:00Z"}}""", MediaType.APPLICATION_JSON));
            var run = client.createSimulationRun(org, "slow-queries");
            assertThat(run.incident().affectedServices()).containsExactly("order-service");
            assertThat(run.incident().startedAt()).hasToString("2026-01-15T10:04:00Z");
        } finally {
            MDC.clear();
        }
    }

    @Test
    void errorMapping() {
        server.expect(requestTo("http://ai/internal/simulator/runs")).andRespond(withStatus(HttpStatus.NOT_FOUND));
        assertThatThrownBy(() -> client.createSimulationRun(org, "nope"))
                .isInstanceOfSatisfying(ResponseStatusException.class, e -> assertThat(e.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST));

        server.reset();
        server.expect(requestTo("http://ai/internal/simulator/runs")).andRespond(withStatus(HttpStatus.UNPROCESSABLE_CONTENT));
        assertThatThrownBy(() -> client.createSimulationRun(org, "x"))
                .isInstanceOfSatisfying(ResponseStatusException.class, e -> assertThat(e.getStatusCode()).isEqualTo(HttpStatus.BAD_GATEWAY));

        server.reset();
        server.expect(requestTo("http://ai/internal/simulator/runs")).andRespond(withServerError());
        assertThatThrownBy(() -> client.createSimulationRun(org, "x"))
                .isInstanceOfSatisfying(ResponseStatusException.class, e -> assertThat(e.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE));
    }

    @Test
    void investigationContract() {
        var inv = UUID.fromString("22222222-2222-2222-2222-222222222222");
        server.expect(requestTo("http://ai/internal/investigations"))
                .andExpect(content().json("""
                        {"organization_id":"%s","token_budget":30000,"memory_strategy":"banyan","incident":{"title":"t"}}""".formatted(org)))
                .andRespond(withStatus(HttpStatus.ACCEPTED).contentType(MediaType.APPLICATION_JSON)
                        .body("{\"id\":\"" + inv + "\",\"status\":\"QUEUED\",\"provider\":\"heuristic\"}"));
        assertThat(client.startInvestigation(org, java.util.Map.of("title", "t"), 30000, "banyan")).containsEntry("provider", "heuristic");

        server.reset();
        server.expect(requestTo("http://ai/internal/investigations")).andRespond(withStatus(HttpStatus.UNPROCESSABLE_CONTENT));
        assertThatThrownBy(() -> client.startInvestigation(org, java.util.Map.of(), 30000, "banyan"))
                .isInstanceOfSatisfying(ResponseStatusException.class, e -> assertThat(e.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST));

        server.reset();
        server.expect(requestTo("http://ai/internal/investigations/" + inv + "/decisions"))
                .andExpect(content().json("""
                        {"organization_id":"%s","decisions":[{"action_id":"a","approved":true}]}""".formatted(org)))
                .andRespond(withStatus(HttpStatus.CONFLICT));
        assertThat(client.submitDecisions(inv, org, java.util.List.of(java.util.Map.of("action_id", "a", "approved", true)))).isFalse();
    }
}
