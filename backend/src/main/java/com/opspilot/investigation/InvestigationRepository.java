package com.opspilot.investigation;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface InvestigationRepository extends JpaRepository<Investigation, UUID> {

    Optional<Investigation> findFirstByIncidentIdAndOrganizationIdOrderByCreatedAtDesc(UUID incidentId, UUID organizationId);

    List<Investigation> findByIncidentIdAndOrganizationIdOrderByCreatedAtDesc(UUID incidentId, UUID organizationId);

    Optional<Investigation> findFirstByIncidentIdAndStatusIn(UUID incidentId, Collection<String> statuses);

    List<Investigation> findByStatusIn(Collection<String> statuses);
}
