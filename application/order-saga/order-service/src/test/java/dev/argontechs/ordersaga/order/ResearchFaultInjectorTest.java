package dev.argontechs.ordersaga.order;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ResearchFaultInjectorTest {

    private static final String TARGET =
            "ec45b7b1-9d14-4c4d-8739-3f9c85b1ef20";

    private static final String OTHER =
            "7a846021-8f22-44cb-86e8-0d61ce56ab34";

    @Test
    void disabledInjectorPreservesOriginalValues() {
        var injector = new ResearchFaultInjector(
                false, TARGET, "PAY-01");

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("100.00")))
                .isEqualByComparingTo("100.00");
    }

    @Test
    void pay01CorruptsOnlyCalculatedTotal() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-01");

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("100.00")))
                .isEqualByComparingTo("110.00");

        assertThat(injector.transformUnitPrice(
                TARGET, new BigDecimal("50.00")))
                .isEqualByComparingTo("50.00");
    }

    @Test
    void pay02CorruptsOnlyUnitPrice() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-02");

        assertThat(injector.transformUnitPrice(
                TARGET, new BigDecimal("50.00")))
                .isEqualByComparingTo("55.00");

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("110.00")))
                .isEqualByComparingTo("110.00");
    }

    @Test
    void unrelatedCustomersRemainUnaffected() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-02");

        assertThat(injector.transformUnitPrice(
                OTHER, new BigDecimal("50.00")))
                .isEqualByComparingTo("50.00");
    }

    @Test
    void blankConfigurationDoesNotActivateFault() {
        var injector = new ResearchFaultInjector(
                true, "", "PAY-01");

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("100.00")))
                .isEqualByComparingTo("100.00");
    }

    @Test
    void controlScenarioPreservesOriginalValues() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-00");

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("100.00")))
                .isEqualByComparingTo("100.00");

        assertThat(injector.transformUnitPrice(
                TARGET, new BigDecimal("50.00")))
                .isEqualByComparingTo("50.00");
    }

    @Test
    void invalidScenarioIsRejected() {
        assertThatThrownBy(() ->
                new ResearchFaultInjector(
                        true, TARGET, "UNKNOWN"))
                .isInstanceOf(
                        IllegalArgumentException.class);
    }

    @Test
    void configurableTotalDelta() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-01",
                new BigDecimal("25.00"),
                new BigDecimal("5.00"), 1);

        assertThat(injector.transformTotal(
                TARGET, new BigDecimal("225.75")))
                .isEqualByComparingTo("250.75");
    }

    @Test
    void configurableUnitPriceDelta() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "PAY-02",
                new BigDecimal("10.00"),
                new BigDecimal("1.00"), 1);

        assertThat(injector.transformUnitPrice(
                TARGET, new BigDecimal("75.25")))
                .isEqualByComparingTo("76.25");
    }

    @Test
    void configurableQuantityDelta() {
        var injector = new ResearchFaultInjector(
                true, TARGET, "INV-02",
                new BigDecimal("10.00"),
                new BigDecimal("5.00"), 2);

        assertThat(injector.transformQuantity(
                TARGET, "P100", 5)).isEqualTo(7);

        assertThat(injector.transformQuantity(
                OTHER, "P100", 5)).isEqualTo(5);

        assertThat(injector.transformQuantity(
                TARGET, "P200", 5)).isEqualTo(5);
    }

    @Test
    void rejectsZeroMonetaryDelta() {
        assertThatThrownBy(() ->
                new ResearchFaultInjector(
                        true, TARGET, "PAY-01",
                        BigDecimal.ZERO,
                        new BigDecimal("5.00"), 1))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void rejectsNegativeMonetaryDelta() {
        assertThatThrownBy(() ->
                new ResearchFaultInjector(
                        true, TARGET, "PAY-02",
                        new BigDecimal("10.00"),
                        new BigDecimal("-5.00"), 1))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void rejectsFractionalCentDelta() {
        assertThatThrownBy(() ->
                new ResearchFaultInjector(
                        true, TARGET, "PAY-01",
                        new BigDecimal("1.001"),
                        new BigDecimal("5.00"), 1))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void rejectsInvalidQuantityDelta() {
        for (int delta : new int[]{-1, 0, 3}) {
            assertThatThrownBy(() ->
                    new ResearchFaultInjector(
                            true, TARGET, "INV-02",
                            new BigDecimal("10.00"),
                            new BigDecimal("5.00"), delta))
                    .isInstanceOf(IllegalArgumentException.class);
        }
    }
}
