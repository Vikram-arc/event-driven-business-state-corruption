package dev.argontechs.ordersaga.order;

import java.math.BigDecimal;
import java.math.RoundingMode;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class ResearchFaultInjector {

    private final boolean enabled;
    private final String customerId;
    private final String configuredScenario;
    private final BigDecimal totalDelta;
    private final BigDecimal unitPriceDelta;
    private final int quantityDelta;

    public ResearchFaultInjector(
            boolean enabled,
            String customerId,
            String configuredScenario) {

        this(enabled, customerId, configuredScenario,
                new BigDecimal("10.00"),
                new BigDecimal("5.00"), 1);
    }

    @Autowired
    public ResearchFaultInjector(
            @Value("${research.fault.enabled:false}")
            boolean enabled,
            @Value("${research.fault.customer-id:}")
            String customerId,
            @Value("${research.fault.scenario:PAY-00}")
            String configuredScenario,
            @Value("${research.fault.total-delta:10.00}")
            BigDecimal totalDelta,
            @Value("${research.fault.unit-price-delta:5.00}")
            BigDecimal unitPriceDelta,
            @Value("${research.fault.quantity-delta:1}")
            int quantityDelta) {

        this.enabled = enabled;
        this.customerId = customerId;
        this.configuredScenario = configuredScenario;
        this.totalDelta = validateDelta(totalDelta);
        this.unitPriceDelta = validateDelta(unitPriceDelta);

        if (quantityDelta < 1 || quantityDelta > 2) {
            throw new IllegalArgumentException(
                    "Quantity delta must be 1 or 2");
        }

        this.quantityDelta = quantityDelta;

        if (!java.util.Set.of(
                "PAY-00", "PAY-01", "PAY-02", "INV-02"
        ).contains(configuredScenario)) {
            throw new IllegalArgumentException(
                    "Unsupported research fault scenario");
        }
    }

    private static BigDecimal validateDelta(BigDecimal value) {
        if (value == null || value.signum() <= 0) {
            throw new IllegalArgumentException(
                    "Monetary delta must be positive");
        }

        try {
            return value.setScale(2, RoundingMode.UNNECESSARY);
        } catch (ArithmeticException ex) {
            throw new IllegalArgumentException(
                    "Monetary delta requires cent precision", ex);
        }
    }

    private boolean applies(
            String actualCustomerId,
            String scenario) {

        return enabled
                && !customerId.isBlank()
                && customerId.equals(actualCustomerId)
                && configuredScenario.equals(scenario);
    }

    public int transformQuantity(
            String actualCustomerId,
            String productId,
            int originalQuantity) {

        if (applies(actualCustomerId, "INV-02")
                && "P100".equals(productId)) {
            return Math.addExact(originalQuantity, quantityDelta);
        }

        return originalQuantity;
    }

    public BigDecimal transformUnitPrice(
            String actualCustomerId,
            BigDecimal originalPrice) {

        if (applies(actualCustomerId, "PAY-02")) {
            return originalPrice.add(unitPriceDelta);
        }

        return originalPrice;
    }

    public BigDecimal transformTotal(
            String actualCustomerId,
            BigDecimal originalTotal) {

        if (applies(actualCustomerId, "PAY-01")) {
            return originalTotal.add(totalDelta);
        }

        return originalTotal;
    }
}
