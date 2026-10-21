package local.sales;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Comparator;

/** Offline state roundtrip. An optional real state file is read-only; all output is isolated. */
public final class HarnessStateStoreContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static void check(boolean condition, String reason) {
        if (!condition) throw new AssertionError(reason);
    }
    private static long heapPeakBytes() {
        return ManagementFactory.getMemoryPoolMXBeans().stream().filter(pool -> pool.getType() == MemoryType.HEAP)
                .mapToLong(pool -> pool.getPeakUsage().getUsed()).sum();
    }
    private static byte[] semanticDigest(Path file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (var input = Files.newInputStream(file); JsonParser parser = JSON.getFactory().createParser(input)) {
            JsonToken token;
            while ((token = parser.nextToken()) != null) {
                digest.update((byte) token.id());
                if (token == JsonToken.FIELD_NAME || token == JsonToken.VALUE_STRING || token.isNumeric()) {
                    // Jackson's numeric tree roundtrip can normalize decimal spelling without changing value.
                    String text = token.isNumeric() ? parser.getDecimalValue().stripTrailingZeros().toPlainString() : parser.getText();
                    byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
                    int length = bytes.length;
                    digest.update(new byte[]{(byte)(length >>> 24), (byte)(length >>> 16), (byte)(length >>> 8), (byte)length});
                    digest.update(bytes);
                }
            }
        }
        return digest.digest();
    }
    public static void main(String[] args) throws Exception {
        Path directory = Files.createTempDirectory("harness-state-roundtrip-");
        try {
            Path input;
            if (args.length == 1) input = Path.of(args[0]);
            else {
                input = directory.resolve("fixture.json");
                Files.writeString(input,"{\"customers\":{\"fixture\":{\"messages\":[{\"text\":\"中文😀\"}],\"jobs\":{\"r\":{\"phase\":\"review\",\"through_seq\":9223372036854775807}}}},\"creates\":{},\"business_customers\":{},\"unknown_history\":[null,true,false,1.25]}");
                Path invalid = directory.resolve("invalid.json");
                Files.writeString(invalid,"[]");
                try { HarnessStateStore.read(invalid); throw new AssertionError("non-object state accepted"); }
                catch (IOException expected) { }
            }
            byte[] original = semanticDigest(input);
            long readStarted = System.nanoTime();
            ObjectNode state = HarnessStateStore.read(input);
            long readMs = (System.nanoTime() - readStarted) / 1_000_000;
            long loadedHeap = ManagementFactory.getMemoryMXBean().getHeapMemoryUsage().getUsed();
            long writeMs = 0;
            Path output = directory.resolve("state.json");
            for (int round = 0; round < 3; round++) {
                long started = System.nanoTime();
                HarnessStateStore.write(output,state);
                writeMs += (System.nanoTime() - started) / 1_000_000;
                check(!Files.exists(directory.resolve("state.json.tmp")), "atomic replacement left temporary output");
                check(Arrays.equals(original, semanticDigest(output)), "state tokens or values changed during persistence");
            }
            check(Arrays.equals(original, semanticDigest(input)), "source changed during check");
            System.out.println("PASS state roundtrip input_bytes="+Files.size(input)+" output_bytes="+Files.size(output)
                    +" read_ms="+readMs+" three_writes_ms="+writeMs+" loaded_heap_bytes="+loadedHeap
                    +" heap_pool_peak_sum_bytes="+heapPeakBytes()+" heap_limit_bytes="+Runtime.getRuntime().maxMemory()
                    +" customers="+state.path("customers").size()+" business_customers="+state.path("business_customers").size()
                    +" semantic_sha256="+java.util.HexFormat.of().formatHex(original));
        } finally {
            try (var paths = Files.walk(directory)) {
                for (Path file : paths.sorted(Comparator.reverseOrder()).toList()) Files.delete(file);
            }
        }
    }
}
