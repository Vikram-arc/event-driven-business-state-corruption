import dev.argontechs.ordersaga.messaging.WitnessHttpClient;
import java.math.BigDecimal;
import java.util.UUID;

public class WitnessWireCheck {
    private static void yes(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected effect result");
    }
    private static void fails(Runnable operation) {
        try { operation.run(); }
        catch (IllegalStateException expected) { return; }
        throw new AssertionError("Expected fail-closed effect");
    }
    public static void main(String[] args) {
        String token = System.getenv("WITNESS_TEST_TOKEN");
        String url = args[0], id = args[1];
        var client = new WitnessHttpClient(url, token, id);
        UUID order = UUID.fromString("12345678-1234-1234-1234-123456789abc");
        UUID second = UUID.fromString("12345678-1234-1234-1234-123456789abd");
        UUID invalid = UUID.fromString("12345678-1234-1234-1234-123456789abe");
        var amount = new BigDecimal("301.00");
        if (args[2].equals("REJECT")) {
            fails(() -> client.authorize(order, amount));
            System.out.println("JAVA FAIL-CLOSED CHECK PASS");
            return;
        }
        yes(client.authorize(order, amount));
        yes(client.authorize(order, amount)); // exact retry
        fails(() -> client.authorize(order, new BigDecimal("341.00"))); // same ID, different effect
        yes(client.reserve(order, "P100", 4));
        yes(client.reserve(order, "P100", 4)); // exact retry
        yes(!client.reserve(second, "P100", 7)); // only six left
        fails(() -> client.reserve(invalid, "UNKNOWN", 1));
        boolean booked = client.ship(order);
        yes(booked == args[2].equals("SUCCEED"));
        if (!booked) {
            fails(() -> client.refund(second, new BigDecimal("400.00")));
            client.refund(order, amount);
            client.release(order, "P100", 4);
        }
        var other = new WitnessHttpClient(url, token, "wrong-ledger");
        fails(() -> other.authorize(invalid, amount));
        var unauthorized = new WitnessHttpClient(url, "incorrect-token-1234567890", id);
        fails(() -> unauthorized.authorize(invalid, amount));
        if (booked) {
            client.refund(order, amount);
            client.refund(order, amount);
            client.release(order, "P100", 4);
            client.release(order, "P100", 4);
        }
        System.out.println("JAVA WIRE CHECK PASS " + args[2]);
    }
}
