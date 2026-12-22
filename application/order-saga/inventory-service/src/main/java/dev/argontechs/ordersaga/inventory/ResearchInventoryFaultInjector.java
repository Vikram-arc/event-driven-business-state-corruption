package dev.argontechs.ordersaga.inventory;

import java.util.Set;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class ResearchInventoryFaultInjector {

    private final boolean enabled;
    private final int targetQuantity;
    private final String scenario;
    private final int quantityDelta;

    public ResearchInventoryFaultInjector(
            boolean enabled,
            int targetQuantity,
            String scenario) {

        this(enabled, targetQuantity, scenario, 1);
    }

    @Autowired
    public ResearchInventoryFaultInjector(
            @Value("${research.inventory-fault.enabled:false}")
            boolean enabled,
            @Value("${research.inventory-fault.target-quantity:2}")
            int targetQuantity,
            @Value("${research.inventory-fault.scenario:INV-00}")
            String scenario,
            @Value("${research.inventory-fault.quantity-delta:1}")
            int quantityDelta) {

        this.enabled = enabled;
        this.targetQuantity = targetQuantity;
        this.scenario = scenario;

        if (quantityDelta < 1 || quantityDelta > 2) {
            throw new IllegalArgumentException(
                    "Quantity delta must be 1 or 2");
        }

        this.quantityDelta = quantityDelta;

        if (!Set.of("INV-00", "INV-01", "CMP-01").contains(scenario)) {
            throw new IllegalArgumentException(
                    "Unsupported inventory fault scenario");
        }

        if (enabled && targetQuantity < 1) {
            throw new IllegalArgumentException(
                    "Research fault requires a positive target quantity");
        }
    }

    public boolean shouldSkipRelease(
            String productId,
            int reservedQuantity) {

        return enabled
                && scenario.equals("CMP-01")
                && "P100".equals(productId)
                && reservedQuantity == targetQuantity;
    }

    public int transformQuantity(
            String productId,
            int originalQuantity) {

        if (enabled
                && originalQuantity == targetQuantity
                && scenario.equals("INV-01")
                && "P100".equals(productId)) {

            return Math.addExact(originalQuantity, quantityDelta);
        }

        return originalQuantity;
    }
}
