package dev.argontechs.ordersaga.payment;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import static org.junit.jupiter.api.Assertions.*;

class ResearchPaymentFaultInjectorBindingTest {

    @Test
    void bindsConfiguredFaultParameters() {
        new ApplicationContextRunner()
                .withUserConfiguration(ResearchPaymentFaultInjector.class)
                .withPropertyValues(
                    "research.payment-fault.enabled=true",
                    "research.payment-fault.customer-id=target",
                    "research.payment-fault.scenario=PAY-03",
                    "research.payment-fault.amount-delta=5.00"
                )
                .run(context -> {
            assertNull(context.getStartupFailure());

            var injector = context.getBean(ResearchPaymentFaultInjector.class);

            assertEquals(new BigDecimal("105.00"),
                    injector.transformAmount(
                            "target", new BigDecimal("100.00")));

            assertEquals(new BigDecimal("100.00"),
                    injector.transformAmount(
                            "warmup", new BigDecimal("100.00")));

        });
    }
}
