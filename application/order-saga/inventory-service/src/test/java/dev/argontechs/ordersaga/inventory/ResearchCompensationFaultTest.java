package dev.argontechs.ordersaga.inventory;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ResearchCompensationFaultTest {

    @Test
    void disabledFaultAllowsCompensation() {
        var injector = new ResearchInventoryFaultInjector(
                false, 2, "CMP-01");

        assertFalse(injector.shouldSkipRelease("P100", 2));
    }

    @Test
    void targetedReservationSkipsCompensation() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "CMP-01");

        assertTrue(injector.shouldSkipRelease("P100", 2));
    }

    @Test
    void warmupReservationIsUnaffected() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "CMP-01");

        assertFalse(injector.shouldSkipRelease("P100", 1));
    }

    @Test
    void otherProductIsUnaffected() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "CMP-01");

        assertFalse(injector.shouldSkipRelease("P200", 2));
    }

    @Test
    void inventoryQuantityFaultAllowsCompensation() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "INV-01");

        assertFalse(injector.shouldSkipRelease("P100", 2));
    }

    @Test
    void compensationFaultDoesNotChangeQuantity() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "CMP-01");

        assertEquals(2,
                injector.transformQuantity("P100", 2));
    }
}
