package com.opspilot.incident;

import java.util.List;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface IncidentStatusChangeRepository extends JpaRepository<IncidentStatusChange, UUID> {

    List<IncidentStatusChange> findByIncidentIdOrderByChangedAtAsc(UUID incidentId);
}
