package dev.argontechs.ordersaga.payment;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class ResearchPaymentFaultInjectorTest {

    private static final String TARGET =
            "242f0677-152d-4389-a8f3-055cdc9cfa68";

    private static final BigDecimal ORIGINAL =
            new BigDecimal("100.00");

    @Test
    void disabledFaultPreservesAmount() {
        var injector = new ResearchPaymentFaultInjector(
                false, TARGET, "PAY-03");

        assertEquals(ORIGINAL,
                injector.transformAmount(TARGET, ORIGINAL));
    }

    @Test
    void targetCustomerReceivesCorruptedAmount() {
        var injector = new ResearchPaymentFaultInjector(
                true, TARGET, "PAY-03");

        assertEquals(new BigDecimal("110.00"),
                injector.transformAmount(TARGET, ORIGINAL));
    }

    @Test
    void unrelatedCustomerIsUnaffected() {
        var injector = new ResearchPaymentFaultInjector(
                true, TARGET, "PAY-03");

        assertEquals(ORIGINAL,
                injector.transformAmount("another-customer", ORIGINAL));
    }

    @Test
    void controlScenarioPreservesAmount() {
        var injector = new ResearchPaymentFaultInjector(
                true, TARGET, "PAY-00");

        assertEquals(ORIGINAL,
                injector.transformAmount(TARGET, ORIGINAL));
    }

    @Test
    void unsupportedScenarioIsRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> new ResearchPaymentFaultInjector(
                        true, TARGET, "INVALID"));
    }

    @Test
    void enabledFaultRequiresTargetCustomer() {
        assertThrows(IllegalArgumentException.class,
                () -> new ResearchPaymentFaultInjector(
                        true, "", "PAY-03"));
    }

    @Test
    void configurablePaymentDelta() {
        for (String delta : new String[]{
                "1.00", "5.00", "10.00", "25.00"}) {

            var injector = new ResearchPaymentFaultInjector(
                    true, TARGET, "PAY-03",
                    new BigDecimal(delta));

            assertEquals(
                    ORIGINAL.add(new BigDecimal(delta)),
                    injector.transformAmount(TARGET, ORIGINAL));
        }
    }

    @Test
    void configurableFaultDoesNotAffectOtherCustomers() {
        var injector = new ResearchPaymentFaultInjector(
                true, TARGET, "PAY-03",
                new BigDecimal("25.00"));

        assertEquals(ORIGINAL,
                injector.transformAmount("warmup", ORIGINAL));
    }

    @Test
    void rejectsZeroAndNegativeDelta() {
        for (String delta : new String[]{"0.00", "-1.00"}) {
            assertThrows(IllegalArgumentException.class,
                    () -> new ResearchPaymentFaultInjector(
                            true, TARGET, "PAY-03",
                            new BigDecimal(delta)));
        }
    }

    @Test
    void rejectsFractionalCentDelta() {
        assertThrows(IllegalArgumentException.class,
                () -> new ResearchPaymentFaultInjector(
                        true, TARGET, "PAY-03",
                        new BigDecimal("1.001")));
    }

    @Test
    void disabledConfigurableFaultPreservesAmount() {
        var injector = new ResearchPaymentFaultInjector(
                false, TARGET, "PAY-03",
                new BigDecimal("25.00"));

        assertEquals(ORIGINAL,
                injector.transformAmount(TARGET, ORIGINAL));
    }
}
