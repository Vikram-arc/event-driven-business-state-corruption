package dev.argontechs.ordersaga.order;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import static org.junit.jupiter.api.Assertions.*;

class ResearchFaultInjectorBindingTest {

    @Test
    void bindsConfiguredFaultParameters() {
        new ApplicationContextRunner()
                .withUserConfiguration(ResearchFaultInjector.class)
                .withPropertyValues(
                    "research.fault.enabled=true",
                    "research.fault.customer-id=target",
                    "research.fault.scenario=PAY-01",
                    "research.fault.total-delta=25.00",
                    "research.fault.unit-price-delta=1.00",
                    "research.fault.quantity-delta=2"
                )
                .run(context -> {
            assertNull(context.getStartupFailure());

            var injector = context.getBean(ResearchFaultInjector.class);

            assertEquals(new BigDecimal("125.00"),
                    injector.transformTotal(
                            "target", new BigDecimal("100.00")));

            assertEquals(new BigDecimal("100.00"),
                    injector.transformTotal(
                            "warmup", new BigDecimal("100.00")));

        });
    }
}
