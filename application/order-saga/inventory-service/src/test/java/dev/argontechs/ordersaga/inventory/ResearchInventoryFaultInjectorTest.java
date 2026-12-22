package dev.argontechs.ordersaga.inventory;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ResearchInventoryFaultInjectorTest {

    @Test
    void disabledFaultPreservesQuantity() {
        var injector = new ResearchInventoryFaultInjector(
                false, 2, "INV-01");

        assertEquals(2,
                injector.transformQuantity("P100", 2));
    }

    @Test
    void warmupTransactionIsUnaffected() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "INV-01");

        assertEquals(1,
                injector.transformQuantity("P100", 1));
    }

    @Test
    void targetQuantityIsCorrupted() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "INV-01");

        assertEquals(3,
                injector.transformQuantity("P100", 2));
    }

    @Test
    void otherProductIsUnaffected() {
        var injector = new ResearchInventoryFaultInjector(
                true, 2, "INV-01");

        assertEquals(2,
                injector.transformQuantity("P200", 2));
    }

    @Test
    void configurableReservationDelta() {
        for (int quantity = 2; quantity <= 5; quantity++) {
            for (int delta = 1; delta <= 2; delta++) {
                var injector = new ResearchInventoryFaultInjector(
                        true, quantity, "INV-01", delta);

                assertEquals(quantity + delta,
                        injector.transformQuantity("P100", quantity));
            }
        }
    }

    @Test
    void variableTargetQuantitiesPreserveWarmup() {
        for (int quantity = 2; quantity <= 5; quantity++) {
            var injector = new ResearchInventoryFaultInjector(
                    true, quantity, "INV-01", 2);

            assertEquals(1,
                    injector.transformQuantity("P100", 1));
        }
    }

    @Test
    void compensationFaultTargetsConfiguredQuantity() {
        for (int quantity = 2; quantity <= 5; quantity++) {
            var injector = new ResearchInventoryFaultInjector(
                    true, quantity, "CMP-01", 1);

            assertTrue(
                    injector.shouldSkipRelease("P100", quantity));

            assertFalse(
                    injector.shouldSkipRelease("P100", 1));

            assertFalse(
                    injector.shouldSkipRelease("P200", quantity));
        }
    }

    @Test
    void disabledCompensationFaultPreservesRelease() {
        var injector = new ResearchInventoryFaultInjector(
                false, 5, "CMP-01", 1);

        assertFalse(
                injector.shouldSkipRelease("P100", 5));
    }

    @Test
    void rejectsInvalidQuantityDelta() {
        for (int delta : new int[]{-1, 0, 3}) {
            assertThrows(IllegalArgumentException.class,
                    () -> new ResearchInventoryFaultInjector(
                            true, 2, "INV-01", delta));
        }
    }

    @Test
    void rejectsInvalidTargetQuantity() {
        assertThrows(IllegalArgumentException.class,
                () -> new ResearchInventoryFaultInjector(
                        true, 0, "INV-01", 1));
    }
}
