package com.opspilot.simulation;

import java.util.List;
import java.util.Map;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.opspilot.aiservice.AiServiceClient;

/** Read-only view of the simulator's scenarios (ground truth is never exposed by the AI service). */
@RestController
@RequestMapping("/api/simulation")
public class SimulationController {

    private final AiServiceClient aiService;

    public SimulationController(AiServiceClient aiService) {
        this.aiService = aiService;
    }

    @GetMapping("/scenarios")
    public List<Map<String, Object>> scenarios() {
        return aiService.listScenarios();
    }
}
