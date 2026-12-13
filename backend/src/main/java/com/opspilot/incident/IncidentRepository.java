package com.opspilot.incident;

import java.util.Optional;
import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

/** Every read is scoped by organization: there is deliberately no tenant-agnostic finder in use. */
public interface IncidentRepository extends JpaRepository<Incident, UUID> {

    Optional<Incident> findByIdAndOrganizationId(UUID id, UUID organizationId);

    Page<Incident> findByOrganizationId(UUID organizationId, Pageable pageable);

    Page<Incident> findByOrganizationIdAndStatus(UUID organizationId, IncidentStatus status, Pageable pageable);
}
