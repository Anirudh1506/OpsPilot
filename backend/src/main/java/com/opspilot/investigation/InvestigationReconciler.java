package com.opspilot.investigation;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** Keeps incidents moving when nobody is looking at them: syncs every active investigation periodically. */
@Component
@EnableScheduling
@ConditionalOnProperty(name = "opspilot.reconciler.enabled", havingValue = "true", matchIfMissing = true)
class InvestigationReconciler {

    private static final Logger log = LoggerFactory.getLogger(InvestigationReconciler.class);

    private final InvestigationRepository investigations;
    private final InvestigationService service;

    InvestigationReconciler(InvestigationRepository investigations, InvestigationService service) {
        this.investigations = investigations;
        this.service = service;
    }

    // ponytail: scans all active investigations each tick; page by updated_at if thousands are ever active at once.
    @Scheduled(fixedDelayString = "${opspilot.reconciler.interval:5s}")
    void reconcile() {
        for (var inv : investigations.findByStatusIn(Investigation.ACTIVE)) {
            try {
                service.sync(inv.getId());
            } catch (RuntimeException e) {
                log.warn("Reconcile failed for investigation {}: {}", inv.getId(), e.getMessage());
            }
        }
    }
}
