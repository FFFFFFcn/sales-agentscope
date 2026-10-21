package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Comparator;
import java.util.concurrent.atomic.AtomicInteger;

/** Derived index recovery and exact byte offsets, without touching real business data. */
public final class EventJournalIndexContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    private static String row(int seq) {
        ObjectNode row=JSON.createObjectNode().put("seq",seq).put("customer_id","customer")
                .put("conversation_id","conversation").put("request_id","request").put("id","id-"+seq)
                .put("type","TEXT").put("created_at","2026-10-20T01:00:00Z").put("observed_at","2026-10-20T01:00:00Z");
        row.putObject("payload").put("text","中文🙂-"+seq);return row.toString();
    }
    public static void main(String[] args)throws Exception {
        Path root=Files.createTempDirectory("journal-index-check-");
        try {
            Path file=root.resolve("customer.jsonl");
            Files.writeString(file,"\r\n"+row(1)+"\r\n\r"+row(2)+"\r"+row(3),StandardCharsets.UTF_8);
            byte[] original=Files.readAllBytes(file);
            EventJournal journal=new EventJournal(root,"fixture-key");
            var page=journal.page("customer","conversation","request",0,10,JSON.createObjectNode());
            check(page.path("total").asInt()==3&&page.path("items").get(2).path("payload").path("text").asText().equals("中文🙂-3"),"CRLF, bare CR and unterminated final line preserve UTF-8 offsets");
            Path index=root.resolve(".event-index/customer.jsonl.idx");
            Files.writeString(index,"incomplete sidecar");
            check(journal.page("customer","conversation","request",1,1,JSON.createObjectNode()).path("items").get(0).path("seq").asInt()==2,"size-mismatched sidecar rebuilt from source");
            Files.delete(index);
            check(journal.hasDiseaseOperation("customer","conversation","request")==false,"missing sidecar rebuilt without changing facts");
            var indexedAt=Files.getLastModifiedTime(index);byte[] damaged=Files.readAllBytes(index);damaged[3]=9;
            Files.write(index,damaged);Files.setLastModifiedTime(index,java.nio.file.attribute.FileTime.fromMillis(indexedAt.toMillis()+2000));
            check(journal.page("customer","conversation","request",2,1,JSON.createObjectNode()).path("items").get(0).path("seq").asInt()==3,"same-length changed sidecar rebuilt from source");
            check(Arrays.equals(original,Files.readAllBytes(file)),"index repair never changes source log");
            AtomicInteger visited=new AtomicInteger();
            journal.forEachRequestEvent("customer","conversation","request",event->{
                if(visited.incrementAndGet()==1)journal.host("customer","conversation","request","TEXT",JSON.createObjectNode());
            });
            check(visited.get()==3,"callback append does not extend the in-flight history scan");
            EventJournal reloaded=new EventJournal(root,"fixture-key");
            check(reloaded.page("customer","conversation","request",3,10,JSON.createObjectNode()).path("items").get(0).path("seq").asInt()==4,"append adds newline after unterminated JSON and retains sequence");
            byte[] appended=Files.readAllBytes(file);
            check(Arrays.equals(original,Arrays.copyOf(appended,original.length)),"append preserves original prefix exactly");
            AtomicInteger observed=new AtomicInteger();reloaded.observe(event->observed.incrementAndGet());
            Files.setPosixFilePermissions(index,java.nio.file.attribute.PosixFilePermissions.fromString("r--r--r--"));
            ObjectNode committed=reloaded.host("customer","conversation","request","TEXT",JSON.createObjectNode());
            check(committed.path("seq").asInt()==5&&observed.get()==1,"successful source append still notifies when sidecar is unwritable");
            check(reloaded.page("customer","conversation","request",4,1,JSON.createObjectNode()).path("items").get(0).path("seq").asInt()==5,"failed sidecar append rebuilt before query");
            // Equal hash codes deliberately hit the same negative-lookup filter bits.
            reloaded.python("customer","conversation","request","Aa","2026-10-20T01:00:00Z","TEXT","fixture",JSON.createObjectNode());
            reloaded.python("customer","conversation","request","BB","2026-10-20T01:00:00Z","TEXT","fixture",JSON.createObjectNode());
            for(int i=0;i<18;i++)reloaded.host("other-"+i,"conversation","request","TEXT",JSON.createObjectNode());
            reloaded.python("customer","conversation","request","Aa","2026-10-20T01:00:00Z","TEXT","fixture",JSON.createObjectNode());
            check(reloaded.page("customer","conversation","request",0,20,JSON.createObjectNode()).path("total").asInt()==7,"filter collisions never suppress distinct IDs and eviction retains exact dedup");
            Files.delete(file);
            try {reloaded.host("customer","conversation","request","TEXT",JSON.createObjectNode());throw new AssertionError("missing source accepted");}
            catch(java.io.UncheckedIOException expected){check(!Files.exists(file),"missing source fails closed without restarting sequence");}
            System.out.println("EventJournalIndexContractCheck passed: UTF-8 offsets, line endings, sidecar rebuild, read-only source, append boundary, reentrant scan and missing-source rejection.");
        } finally {
            try(var files=Files.walk(root)){for(Path p:files.sorted(Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}
        }
    }
}
