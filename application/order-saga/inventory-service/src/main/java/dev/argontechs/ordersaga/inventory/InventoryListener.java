package dev.argontechs.ordersaga.inventory;

import dev.argontechs.ordersaga.events.PaymentAuthorized;
import dev.argontechs.ordersaga.events.OrderItem;
import dev.argontechs.ordersaga.events.ShipmentFailed;
import dev.argontechs.ordersaga.events.Topics;
import dev.argontechs.ordersaga.messaging.IdempotencyGuard;
import org.springframework.kafka.annotation.KafkaHandler;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

@Component
@KafkaListener(topics = {Topics.PAYMENTS, Topics.SHIPPING}, groupId = "${spring.kafka.consumer.group-id}")
public class InventoryListener {

    private static final org.slf4j.Logger researchLog =
            org.slf4j.LoggerFactory.getLogger(
                    "research.fault.activation");

    private final InventoryService inventory;
    private final IdempotencyGuard guard;
    private final ResearchInventoryFaultInjector researchFault;

    public InventoryListener(
            InventoryService inventory,
            IdempotencyGuard guard,
            ResearchInventoryFaultInjector researchFault) {
        this.inventory = inventory;
        this.guard = guard;
        this.researchFault = researchFault;
    }

    @KafkaHandler
    @Transactional
    public void on(PaymentAuthorized event) {
        if (!guard.firstTime(event.getEventId())) return;
        var items = event.getItems().stream()
                .map(item -> {
                    int quantity = researchFault.transformQuantity(
                            item.getProductId(),
                            item.getQuantity());

                    if (quantity != item.getQuantity()) {
                        researchLog.info(
                            "RESEARCH_FAULT_ACTIVATED scenario=INV-01 orderId={} field=reservationQuantity before={} after={}",
                            event.getOrderId(),
                            item.getQuantity(),
                            quantity);
                    }

                    return OrderItem.newBuilder(item)
                            .setQuantity(quantity)
                            .build();
                })
                .toList();

        inventory.reserve(event.getOrderId(), items);
    }

    @KafkaHandler
    @Transactional
    public void on(ShipmentFailed event) {
        if (!guard.firstTime(event.getEventId())) return;
        inventory.release(event.getOrderId());
    }

    @KafkaHandler(isDefault = true)
    public void ignore(Object event) {}
}
