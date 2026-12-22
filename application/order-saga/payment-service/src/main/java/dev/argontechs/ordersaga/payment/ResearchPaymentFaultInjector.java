package dev.argontechs.ordersaga.payment;

import java.math.BigDecimal;
import java.math.RoundingMode;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class ResearchPaymentFaultInjector {

    private final boolean enabled;
    private final String customerId;
    private final String scenario;
    private final BigDecimal amountDelta;

    public ResearchPaymentFaultInjector(
            boolean enabled,
            String customerId,
            String scenario) {

        this(enabled, customerId, scenario,
                new BigDecimal("10.00"));
    }

    @Autowired
    public ResearchPaymentFaultInjector(
            @Value("${research.payment-fault.enabled:false}")
            boolean enabled,
            @Value("${research.payment-fault.customer-id:}")
            String customerId,
            @Value("${research.payment-fault.scenario:PAY-00}")
            String scenario,
            @Value("${research.payment-fault.amount-delta:10.00}")
            BigDecimal amountDelta) {

        this.enabled = enabled;
        this.customerId = customerId;
        this.scenario = scenario;

        if (amountDelta == null || amountDelta.signum() <= 0) {
            throw new IllegalArgumentException(
                    "Payment delta must be positive");
        }

        try {
            this.amountDelta = amountDelta.setScale(
                    2, RoundingMode.UNNECESSARY);
        } catch (ArithmeticException ex) {
            throw new IllegalArgumentException(
                    "Payment delta requires cent precision", ex);
        }

        if (!java.util.Set.of("PAY-00", "PAY-03")
                .contains(scenario)) {
            throw new IllegalArgumentException(
                    "Unsupported payment fault scenario");
        }

        if (enabled && customerId.isBlank()) {
            throw new IllegalArgumentException(
                    "Research fault requires a target customer");
        }
    }

    public BigDecimal transformAmount(
            String actualCustomerId,
            BigDecimal originalAmount) {

        if (enabled
                && customerId.equals(actualCustomerId)
                && scenario.equals("PAY-03")) {

            return originalAmount.add(amountDelta);
        }

        return originalAmount;
    }
}
