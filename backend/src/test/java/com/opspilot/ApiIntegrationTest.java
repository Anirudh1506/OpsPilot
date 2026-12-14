package com.opspilot;

import static org.hamcrest.Matchers.containsInAnyOrder;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.not;
import static org.hamcrest.Matchers.hasKey;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.times;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.argThat;
import static org.hamcrest.Matchers.contains;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.web.server.ResponseStatusException;

import com.jayway.jsonpath.JsonPath;
import com.opspilot.aiservice.AiServiceClient;
import com.opspilot.aiservice.AiServiceClient.SimulationRun;
import com.opspilot.aiservice.AiServiceClient.SuggestedIncident;

/** End-to-end API tests against the opspilot_test database. The AI service is mocked. */
@SpringBootTest
@AutoConfigureMockMvc
class ApiIntegrationTest {

    @Autowired
    MockMvc mvc;

    @MockitoBean
    AiServiceClient aiService;

    // ---- helpers ---------------------------------------------------------------------------

    record Session(String token, String orgId) {
    }

    Session register(String org) throws Exception {
        var email = "u-" + UUID.randomUUID() + "@example.com";
        var body = mvc.perform(json(post("/api/auth/register"), """
                        {"organizationName":"%s","email":"%s","displayName":"Admin","password":"correct-horse-battery"}
                        """.formatted(org, email)))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return new Session(JsonPath.read(body, "$.token"), JsonPath.read(body, "$.user.organizationId"));
    }

    static MockHttpServletRequestBuilder json(MockHttpServletRequestBuilder b, String body) {
        return b.contentType(MediaType.APPLICATION_JSON).content(body);
    }

    static MockHttpServletRequestBuilder as(Session s, MockHttpServletRequestBuilder b) {
        return b.header("Authorization", "Bearer " + s.token());
    }

    String createIncident(Session s) throws Exception {
        var started = Instant.now().minus(30, ChronoUnit.MINUTES);
        var body = mvc.perform(as(s, json(post("/api/incidents"), """
                        {"title":"Checkout errors","severity":"SEV2","affectedServices":["payment-api"],"startedAt":"%s"}
                        """.formatted(started))))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsString();
        return JsonPath.read(body, "$.id");
    }

    // ---- auth ------------------------------------------------------------------------------

    @Test
    void registerLoginAndMe() throws Exception {
        var email = "Alice-" + UUID.randomUUID() + "@Example.com";
        mvc.perform(json(post("/api/auth/register"), """
                {"organizationName":"Acme","email":"%s","displayName":"Alice","password":"correct-horse-battery"}
                """.formatted(email))).andExpect(status().isCreated()).andExpect(jsonPath("$.user.role").value("ADMIN"));
        // duplicate (case-insensitive)
        mvc.perform(json(post("/api/auth/register"), """
                {"organizationName":"Acme","email":"%s","displayName":"Alice","password":"correct-horse-battery"}
                """.formatted(email.toLowerCase()))).andExpect(status().isConflict());

        var login = mvc.perform(json(post("/api/auth/login"), """
                {"email":"%s","password":"correct-horse-battery"}""".formatted(email)))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String token = JsonPath.read(login, "$.token");
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.email").value(email.toLowerCase()))
                .andExpect(jsonPath("$", not(hasKey("passwordHash"))));
    }

    @Test
    void loginFailuresAreIndistinguishable() throws Exception {
        var s = register("Acme");
        var me = mvc.perform(as(s, get("/api/auth/me"))).andReturn().getResponse().getContentAsString();
        String email = JsonPath.read(me, "$.email");
        mvc.perform(json(post("/api/auth/login"), """
                {"email":"%s","password":"wrong-password-123"}""".formatted(email)))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail").value("Invalid email or password"));
        mvc.perform(json(post("/api/auth/login"), """
                {"email":"nobody-%s@example.com","password":"wrong-password-123"}""".formatted(UUID.randomUUID())))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.detail").value("Invalid email or password"));
    }

    @Test
    void registrationValidation() throws Exception {
        mvc.perform(json(post("/api/auth/register"), """
                {"organizationName":"Acme","email":"not-an-email","displayName":"A","password":"short"}"""))
                .andExpect(status().isBadRequest())
                .andExpect(header().string("Content-Type", "application/problem+json"));
    }

    @Test
    void protectedEndpointsRequireValidToken() throws Exception {
        mvc.perform(get("/api/incidents")).andExpect(status().isUnauthorized());
        var s = register("Acme");
        var tampered = s.token().substring(0, s.token().length() - 4) + "AAAA";
        mvc.perform(get("/api/incidents").header("Authorization", "Bearer " + tampered)).andExpect(status().isUnauthorized());
    }

    @Test
    void onlyAdminsCreateUsersAndMembersShareTheOrganization() throws Exception {
        var admin = register("Acme");
        var incidentId = createIncident(admin);
        var memberEmail = "m-" + UUID.randomUUID() + "@example.com";
        mvc.perform(as(admin, json(post("/api/users"), """
                {"email":"%s","displayName":"Mo","password":"correct-horse-battery","role":"MEMBER"}""".formatted(memberEmail))))
                .andExpect(status().isCreated()).andExpect(jsonPath("$.role").value("MEMBER"));

        var login = mvc.perform(json(post("/api/auth/login"), """
                {"email":"%s","password":"correct-horse-battery"}""".formatted(memberEmail)))
                .andReturn().getResponse().getContentAsString();
        var member = new Session(JsonPath.read(login, "$.token"), admin.orgId());
        mvc.perform(as(member, get("/api/incidents/" + incidentId))).andExpect(status().isOk());
        mvc.perform(as(member, json(post("/api/users"), """
                {"email":"x-%s@example.com","displayName":"X","password":"correct-horse-battery","role":"ADMIN"}""".formatted(UUID.randomUUID()))))
                .andExpect(status().isForbidden());
        mvc.perform(as(member, get("/api/users"))).andExpect(status().isOk()).andExpect(jsonPath("$", hasSize(2)));
    }

    // ---- incidents -------------------------------------------------------------------------

    @Test
    void incidentLifecycle() throws Exception {
        var s = register("Acme");
        var id = createIncident(s);
        mvc.perform(as(s, get("/api/incidents/" + id)))
                .andExpect(jsonPath("$.status").value("OPEN"))
                .andExpect(jsonPath("$.allowedTransitions", containsInAnyOrder("INVESTIGATING", "CANCELLED")));

        mvc.perform(as(s, json(post("/api/incidents/" + id + "/transitions"), """
                {"targetStatus":"RESOLVED"}"""))).andExpect(status().isConflict());
        mvc.perform(as(s, json(post("/api/incidents/" + id + "/transitions"), """
                {"targetStatus":"INVESTIGATING","reason":"Starting investigation"}"""))).andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("INVESTIGATING"));
        mvc.perform(as(s, json(patch("/api/incidents/" + id), """
                {"severity":"SEV1","affectedServices":["payment-api","order-service"]}"""))).andExpect(status().isOk())
                .andExpect(jsonPath("$.severity").value("SEV1")).andExpect(jsonPath("$.title").value("Checkout errors"))
                .andExpect(jsonPath("$.affectedServices", hasSize(2)));
        mvc.perform(as(s, json(post("/api/incidents/" + id + "/transitions"), """
                {"targetStatus":"RESOLVED"}"""))).andExpect(status().isOk());

        // terminal: no edits, no transitions
        mvc.perform(as(s, json(patch("/api/incidents/" + id), """
                {"title":"x"}"""))).andExpect(status().isConflict());
        mvc.perform(as(s, json(post("/api/incidents/" + id + "/transitions"), """
                {"targetStatus":"INVESTIGATING"}"""))).andExpect(status().isConflict());

        mvc.perform(as(s, get("/api/incidents/" + id + "/history")))
                .andExpect(jsonPath("$", hasSize(3)))
                .andExpect(jsonPath("$[0].toStatus").value("OPEN"))
                .andExpect(jsonPath("$[1].reason").value("Starting investigation"))
                .andExpect(jsonPath("$[2].toStatus").value("RESOLVED"));
    }

    @Test
    void incidentValidation() throws Exception {
        var s = register("Acme");
        var now = Instant.now();
        for (var body : List.of(
                """
                {"title":"x","severity":"SEV2","affectedServices":[],"startedAt":"%s"}""".formatted(now),
                """
                {"title":"x","severity":"SEV9","affectedServices":["a"],"startedAt":"%s"}""".formatted(now),
                """
                {"title":"x","severity":"SEV2","affectedServices":["Bad Name!"],"startedAt":"%s"}""".formatted(now),
                """
                {"title":"x","severity":"SEV2","affectedServices":["a"],"startedAt":"%s","endedAt":"%s"}""".formatted(now, now.minusSeconds(60)),
                """
                {"title":"x","severity":"SEV2","affectedServices":["a"],"startedAt":"%s"}""".formatted(now.plus(1, ChronoUnit.DAYS)),
                "{not json")) {
            mvc.perform(as(s, json(post("/api/incidents"), body))).andExpect(status().isBadRequest());
        }
        mvc.perform(as(s, get("/api/incidents?size=500"))).andExpect(status().isBadRequest());
        mvc.perform(as(s, get("/api/incidents/not-a-uuid"))).andExpect(status().isBadRequest());
        mvc.perform(as(s, get("/api/incidents/" + UUID.randomUUID()))).andExpect(status().isNotFound());
    }

    @Test
    void tenantsAreIsolated() throws Exception {
        var a = register("A");
        var b = register("B");
        var id = createIncident(a);
        mvc.perform(as(b, get("/api/incidents/" + id))).andExpect(status().isNotFound());
        mvc.perform(as(b, get("/api/incidents/" + id + "/history"))).andExpect(status().isNotFound());
        mvc.perform(as(b, json(patch("/api/incidents/" + id), """
                {"title":"pwned"}"""))).andExpect(status().isNotFound());
        mvc.perform(as(b, json(post("/api/incidents/" + id + "/transitions"), """
                {"targetStatus":"CANCELLED"}"""))).andExpect(status().isNotFound());
        mvc.perform(as(b, get("/api/incidents"))).andExpect(jsonPath("$.totalItems").value(0));
        mvc.perform(as(a, get("/api/incidents"))).andExpect(jsonPath("$.totalItems").value(1));
    }

    @Test
    void listFiltersByStatusAndPaginates() throws Exception {
        var s = register("Acme");
        var first = createIncident(s);
        createIncident(s);
        createIncident(s);
        mvc.perform(as(s, json(post("/api/incidents/" + first + "/transitions"), """
                {"targetStatus":"CANCELLED"}"""))).andExpect(status().isOk());
        mvc.perform(as(s, get("/api/incidents?status=CANCELLED")))
                .andExpect(jsonPath("$.totalItems").value(1)).andExpect(jsonPath("$.items[0].id").value(first));
        mvc.perform(as(s, get("/api/incidents?size=2&page=1")))
                .andExpect(jsonPath("$.totalItems").value(3)).andExpect(jsonPath("$.items", hasSize(1)));
    }

    @Test
    void createFromScenarioUsesSimulatorRun() throws Exception {
        var s = register("Acme");
        var runId = UUID.randomUUID();
        var started = Instant.now().minus(25, ChronoUnit.MINUTES);
        when(aiService.createSimulationRun(eq(UUID.fromString(s.orgId())), eq("slow-queries"))).thenReturn(
                new SimulationRun(runId, "slow-queries", started.minusSeconds(240),
                        new SuggestedIncident("order-service very slow", "Alert", "SEV2", List.of("order-service"), started)));
        mvc.perform(as(s, json(post("/api/incidents/from-scenario"), """
                {"scenarioId":"slow-queries"}"""))).andExpect(status().isCreated())
                .andExpect(jsonPath("$.simulationRunId").value(runId.toString()))
                .andExpect(jsonPath("$.status").value("OPEN"))
                .andExpect(jsonPath("$.affectedServices[0]").value("order-service"));

        when(aiService.createSimulationRun(any(), eq("nope"))).thenThrow(new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unknown scenario: nope"));
        mvc.perform(as(s, json(post("/api/incidents/from-scenario"), """
                {"scenarioId":"nope"}"""))).andExpect(status().isBadRequest());

        when(aiService.createSimulationRun(any(), eq("deployment-regression"))).thenThrow(new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "AI service unavailable"));
        mvc.perform(as(s, json(post("/api/incidents/from-scenario"), """
                {"scenarioId":"deployment-regression"}"""))).andExpect(status().isServiceUnavailable());
        mvc.perform(as(s, get("/api/incidents"))).andExpect(jsonPath("$.totalItems").value(1)); // failures created nothing
    }

    // ---- cross-cutting ---------------------------------------------------------------------

    @Test
    void healthHidesDetailsFromAnonymousCallers() throws Exception {
        mvc.perform(get("/actuator/health")).andExpect(jsonPath("$", not(hasKey("components"))));
        var s = register("Acme");
        mvc.perform(as(s, get("/actuator/health"))).andExpect(jsonPath("$.components.db.status").value("UP"));
    }

    @Test
    void correlationIdIsEchoedOrGenerated() throws Exception {
        mvc.perform(get("/actuator/health").header("X-Correlation-ID", "abc-123"))
                .andExpect(header().string("X-Correlation-ID", "abc-123"));
        mvc.perform(get("/actuator/health").header("X-Correlation-ID", "bad value\ninjected"))
                .andExpect(header().string("X-Correlation-ID", not("bad value\ninjected")));
    }

    // ---- investigations, approvals, audit ----------------------------------------------------

    Session member(Session admin) throws Exception {
        var email = "m-" + UUID.randomUUID() + "@example.com";
        mvc.perform(as(admin, json(post("/api/users"), """
                {"email":"%s","displayName":"Mo","password":"correct-horse-battery","role":"MEMBER"}""".formatted(email))))
                .andExpect(status().isCreated());
        var login = mvc.perform(json(post("/api/auth/login"), """
                {"email":"%s","password":"correct-horse-battery"}""".formatted(email))).andReturn().getResponse().getContentAsString();
        return new Session(JsonPath.read(login, "$.token"), admin.orgId());
    }

    static Map<String, Object> remote(String status, String outcome, UUID actionId, boolean withResults) {
        var progress = new java.util.HashMap<String, Object>();
        progress.put("usage", Map.of("total_tokens", 9000, "llm_calls", 6, "tool_calls", 7));
        progress.put("report", Map.of("root_cause", "order-service 2.14.0 introduced an NPE", "category", "deployment_regression",
                "root_cause_service", "order-service", "confidence", 0.95));
        progress.put("actions", List.of(Map.of("id", actionId.toString(), "type", "rollback_deployment", "service", "order-service",
                "version", "2.14.0", "rationale", "Roll back", "risk", "low", "evidence_ids", List.of("E2", "E3"))));
        if (outcome != null) {
            progress.put("outcome", outcome);
        }
        if (withResults) {
            progress.put("remediation_results", List.of(Map.of("action_id", actionId.toString(), "type", "rollback_deployment",
                    "service", "order-service", "outcome", "mitigated", "recovered", true, "executed_at", Instant.now().toString(),
                    "verification", List.of())));
        }
        var doc = new java.util.HashMap<String, Object>();
        doc.put("status", status);
        doc.put("completion_reason", "sufficient_evidence");
        doc.put("progress", progress);
        return doc;
    }

    @Test
    void investigationApprovalAndResolution() throws Exception {
        var admin = register("Acme");
        var incidentId = createIncident(admin);
        var org = UUID.fromString(admin.orgId());
        var invId = UUID.randomUUID();
        var actionId = UUID.randomUUID();
        when(aiService.startInvestigation(eq(org), any(), eq(30000), eq("banyan"))).thenReturn(Map.of("id", invId.toString(), "provider", "heuristic"));

        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), """
                {"tokenBudget":30000}"""))).andExpect(status().isAccepted()).andExpect(jsonPath("$.id").value(invId.toString()));
        // idempotent: a second start returns the active investigation
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), """
                {"tokenBudget":30000}"""))).andExpect(status().isOk()).andExpect(jsonPath("$.id").value(invId.toString()));
        verify(aiService, times(1)).startInvestigation(any(), any(), anyInt(), any());
        mvc.perform(as(admin, get("/api/incidents/" + incidentId))).andExpect(jsonPath("$.status").value("INVESTIGATING"));

        when(aiService.getInvestigation(invId, org)).thenReturn(remote("AWAITING_APPROVAL", null, actionId, false));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/investigation"))).andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("AWAITING_APPROVAL")).andExpect(jsonPath("$.tokensUsed").value(9000))
                .andExpect(jsonPath("$.progress.report.category").value("deployment_regression"));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId))).andExpect(jsonPath("$.status").value("AWAITING_APPROVAL"))
                .andExpect(jsonPath("$.rootCause").value("order-service 2.14.0 introduced an NPE"));
        mvc.perform(as(admin, get("/api/approvals"))).andExpect(jsonPath("$", hasSize(1)));

        var decision = "/api/incidents/" + incidentId + "/actions/" + actionId + "/decision";
        mvc.perform(as(member(admin), json(post(decision), """
                {"approved":true}"""))).andExpect(status().isForbidden());
        mvc.perform(as(admin, json(post(decision), """
                {"approved":true,"reason":"Matches the deployment timeline"}"""))).andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("APPROVED"));
        verify(aiService).submitDecisions(eq(invId), eq(org), argThat(
                d -> d.size() == 1 && Boolean.TRUE.equals(d.get(0).get("approved"))));
        mvc.perform(as(admin, json(post(decision), """
                {"approved":false}"""))).andExpect(status().isConflict());

        when(aiService.getInvestigation(invId, org)).thenReturn(remote("COMPLETED", "resolved", actionId, true));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/investigation"))).andExpect(jsonPath("$.outcome").value("resolved"));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId))).andExpect(jsonPath("$.status").value("RESOLVED"))
                .andExpect(jsonPath("$.resolvedAt").exists());
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/actions"))).andExpect(jsonPath("$[0].status").value("EXECUTED"));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/audit")))
                .andExpect(jsonPath("$[*].action", contains("INCIDENT_CREATED", "INVESTIGATION_STARTED",
                        "INVESTIGATION_AWAITING_APPROVAL", "REMEDIATION_APPROVED", "REMEDIATION_EXECUTED", "INVESTIGATION_COMPLETED")))
                .andExpect(jsonPath("$[3].details.reason").value("Matches the deployment timeline"))
                .andExpect(jsonPath("$[3].actorName").value("Admin"))
                .andExpect(jsonPath("$[2].actorName").value("OpsPilot (system)"));
        mvc.perform(as(admin, get("/api/stats"))).andExpect(jsonPath("$.investigations.total").value(1))
                .andExpect(jsonPath("$.actionsByStatus.EXECUTED").value(1)).andExpect(jsonPath("$.incidentsByStatus.RESOLVED").value(1));

        // another tenant sees none of it
        var other = register("Globex");
        mvc.perform(as(other, get("/api/incidents/" + incidentId + "/investigation"))).andExpect(status().isNotFound());
        mvc.perform(as(other, json(post(decision), """
                {"approved":true}"""))).andExpect(status().isNotFound());
        mvc.perform(as(other, get("/api/incidents/" + incidentId + "/audit"))).andExpect(jsonPath("$", hasSize(0)));
    }

    @Test
    void failedInvestigationFailsIncidentAndCanBeRetried() throws Exception {
        var admin = register("Acme");
        var incidentId = createIncident(admin);
        var org = UUID.fromString(admin.orgId());
        var first = UUID.randomUUID();
        when(aiService.startInvestigation(eq(org), any(), anyInt(), any()))
                .thenReturn(Map.of("id", first.toString(), "provider", "heuristic"), Map.of("id", UUID.randomUUID().toString(), "provider", "heuristic"));
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), "{}"))).andExpect(status().isAccepted());
        when(aiService.getInvestigation(first, org)).thenReturn(Map.of("status", "FAILED", "error", "RuntimeError: boom", "progress", Map.of()));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/investigation"))).andExpect(jsonPath("$.status").value("FAILED"))
                .andExpect(jsonPath("$.error").value("RuntimeError: boom"));
        mvc.perform(as(admin, get("/api/incidents/" + incidentId))).andExpect(jsonPath("$.status").value("FAILED"));
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), "{}"))).andExpect(status().isAccepted());
        mvc.perform(as(admin, get("/api/incidents/" + incidentId))).andExpect(jsonPath("$.status").value("INVESTIGATING"));
    }

    @Test
    void investigationValidationAndTerminalIncidents() throws Exception {
        var admin = register("Acme");
        var incidentId = createIncident(admin);
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), """
                {"tokenBudget":100}"""))).andExpect(status().isBadRequest());
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), """
                {"memoryStrategy":"everything"}"""))).andExpect(status().isBadRequest());
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/transitions"), """
                {"targetStatus":"CANCELLED"}"""))).andExpect(status().isOk());
        mvc.perform(as(admin, json(post("/api/incidents/" + incidentId + "/investigations"), "{}"))).andExpect(status().isConflict());
        mvc.perform(as(admin, get("/api/incidents/" + incidentId + "/investigation"))).andExpect(status().isNotFound());
    }
}
