package dev.argontechs.ordersaga.order;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ResearchQuantityFaultTest {

    private static final String TARGET =
            "82468e3c-a32b-4b6f-8857-10d90229db76";

    @Test
    void disabledFaultPreservesQuantity() {
        var injector = new ResearchFaultInjector(
                false, TARGET, "INV-02");

        assertEquals(2,
                injector.transformQuantity(TARGET, "P100", 2));
    }

    @Test
    void targetQuantityIsCorrupted() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "INV-02");

        assertEquals(3,
                injector.transformQuantity(TARGET, "P100", 2));
    }

    @Test
    void otherCustomerIsUnaffected() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "INV-02");

        assertEquals(2,
                injector.transformQuantity(
                        "other-customer", "P100", 2));
    }

    @Test
    void otherProductIsUnaffected() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "INV-02");

        assertEquals(2,
                injector.transformQuantity(TARGET, "P200", 2));
    }

    @Test
    void paymentScenarioDoesNotChangeQuantity() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-02");

        assertEquals(2,
                injector.transformQuantity(TARGET, "P100", 2));
    }

    @Test
    void quantityScenarioDoesNotChangePriceOrTotal() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "INV-02");

        var price = new BigDecimal("50.00");
        var total = new BigDecimal("150.00");

        assertEquals(price,
                injector.transformUnitPrice(TARGET, price));

        assertEquals(total,
                injector.transformTotal(TARGET, total));
    }
}
