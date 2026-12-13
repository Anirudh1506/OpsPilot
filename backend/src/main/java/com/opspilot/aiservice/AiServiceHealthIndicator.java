package com.opspilot.aiservice;

import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.stereotype.Component;

/** Exposes the AI service's reachability as "aiService" in /actuator/health. */
@Component("aiService")
public class AiServiceHealthIndicator implements HealthIndicator {

    private final AiServiceClient client;

    public AiServiceHealthIndicator(AiServiceClient client) {
        this.client = client;
    }

    @Override
    public Health health() {
        try {
            var body = client.health();
            // The AI service answers DEGRADED when its own DB link is down; surface that as DOWN here.
            var builder = "UP".equals(body.get("status")) ? Health.up() : Health.down();
            return builder.withDetails(body).build();
        } catch (RuntimeException e) {
            return Health.down().withDetail("error", e.getClass().getSimpleName()).build();
        }
    }
}
