package com.opspilot.stats;

import java.util.Map;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import com.opspilot.aiservice.AiServiceClient;
import com.opspilot.auth.CurrentUser;

/** Organization-wide statistics and AI configuration for the dashboard and system views. */
@RestController
public class StatsController {

    private final JdbcClient jdbc;
    private final AiServiceClient ai;

    public StatsController(JdbcClient jdbc, AiServiceClient ai) {
        this.jdbc = jdbc;
        this.ai = ai;
    }

    @GetMapping("/api/stats")
    public Map<String, Object> stats(@AuthenticationPrincipal Jwt jwt) {
        var org = CurrentUser.from(jwt).organizationId();
        return Map.of(
                "incidentsByStatus", counts("SELECT status AS k, count(*) AS n FROM incidents WHERE organization_id = ? GROUP BY status", org),
                "incidentsBySeverity", counts("SELECT severity AS k, count(*) AS n FROM incidents WHERE organization_id = ? GROUP BY severity", org),
                "investigationsByCompletion", counts("""
                        SELECT coalesce(completion_reason, status) AS k, count(*) AS n FROM investigations WHERE organization_id = ? GROUP BY 1""", org),
                "actionsByStatus", counts("SELECT status AS k, count(*) AS n FROM remediation_actions WHERE organization_id = ? GROUP BY status", org),
                "investigations", jdbc.sql("""
                        SELECT count(*) AS total, coalesce(sum(tokens_used), 0) AS tokens, coalesce(round(avg(tokens_used)), 0) AS avg_tokens,
                               coalesce(round(avg(tool_calls), 1), 0) AS avg_tool_calls, coalesce(round(avg(llm_calls), 1), 0) AS avg_llm_calls
                        FROM investigations WHERE organization_id = ?""").param(org).query().singleRow(),
                "meanMinutesToResolve", jdbc.sql("""
                        SELECT round(avg(extract(epoch FROM resolved_at - detected_at) / 60)::numeric, 1) FROM incidents
                        WHERE organization_id = ? AND resolved_at IS NOT NULL""").param(org).query(Double.class).optional().orElse(0.0));
    }

    @GetMapping("/api/system/ai")
    public Map<String, Object> aiConfig() {
        return ai.config();
    }

    private Map<String, Object> counts(String sql, Object org) {
        var out = new java.util.TreeMap<String, Object>();
        jdbc.sql(sql).param(org).query((rs, i) -> out.put(rs.getString("k"), rs.getLong("n"))).list();
        return out;
    }
}
