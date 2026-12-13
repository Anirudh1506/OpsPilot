package com.opspilot.aiservice;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.health.contributor.Status;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

class AiServiceHealthIndicatorTest {

    private MockRestServiceServer server;
    private AiServiceHealthIndicator indicator;

    @BeforeEach
    void setUp() {
        var builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        indicator = new AiServiceHealthIndicator(new AiServiceClient(builder, "http://ai", "t"));
    }

    @Test
    void upWhenAiServiceUp() {
        server.expect(requestTo("http://ai/health"))
                .andRespond(withSuccess("{\"status\":\"UP\",\"database\":\"UP\"}", MediaType.APPLICATION_JSON));
        assertThat(indicator.health().getStatus()).isEqualTo(Status.UP);
    }

    @Test
    void downWhenAiServiceDegraded() {
        server.expect(requestTo("http://ai/health"))
                .andRespond(withSuccess("{\"status\":\"DEGRADED\",\"database\":\"DOWN\"}", MediaType.APPLICATION_JSON));
        var health = indicator.health();
        assertThat(health.getStatus()).isEqualTo(Status.DOWN);
        assertThat(health.getDetails()).containsEntry("database", "DOWN");
    }

    @Test
    void downWhenAiServiceErrors() {
        server.expect(requestTo("http://ai/health")).andRespond(withServerError());
        assertThat(indicator.health().getStatus()).isEqualTo(Status.DOWN);
    }
}
