package dev.argontechs.ordersaga.inventory;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import static org.junit.jupiter.api.Assertions.*;

class ResearchInventoryFaultInjectorBindingTest {

    @Test
    void bindsConfiguredFaultParameters() {
        new ApplicationContextRunner()
                .withUserConfiguration(ResearchInventoryFaultInjector.class)
                .withPropertyValues(
                    "research.inventory-fault.enabled=true",
                    "research.inventory-fault.target-quantity=5",
                    "research.inventory-fault.scenario=INV-01",
                    "research.inventory-fault.quantity-delta=2"
                )
                .run(context -> {
            assertNull(context.getStartupFailure());

            var injector = context.getBean(ResearchInventoryFaultInjector.class);

            assertEquals(7,
                    injector.transformQuantity("P100", 5));

            assertEquals(1,
                    injector.transformQuantity("P100", 1));

            assertEquals(5,
                    injector.transformQuantity("P200", 5));

        });
    }
}
