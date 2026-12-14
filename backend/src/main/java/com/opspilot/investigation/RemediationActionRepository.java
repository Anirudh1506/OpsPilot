package com.opspilot.investigation;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface RemediationActionRepository extends JpaRepository<RemediationAction, UUID> {

    List<RemediationAction> findByInvestigationIdOrderByCreatedAtAsc(UUID investigationId);

    List<RemediationAction> findByIncidentIdAndOrganizationIdOrderByCreatedAtAsc(UUID incidentId, UUID organizationId);

    List<RemediationAction> findByOrganizationIdAndStatusOrderByCreatedAtAsc(UUID organizationId, String status);

    Optional<RemediationAction> findByIdAndIncidentIdAndOrganizationId(UUID id, UUID incidentId, UUID organizationId);
}
