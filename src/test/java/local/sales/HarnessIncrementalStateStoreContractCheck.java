package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.POJONode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.Arrays;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated persistence contracts. Never opens a business gateway or sends a message. */
public final class HarnessIncrementalStateStoreContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode node=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)node.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return node;
    }
    private static void check(boolean value,String label) {if(!value)throw new AssertionError(label);}
    private static Path area(Path file) {return file.resolveSibling(file.getFileName()+".state");}
    private static Path manifest(Path file) {return area(file).resolve("manifest.json");}
    private static Map<Path,byte[]> blobs(Path file)throws IOException {
        Map<Path,byte[]> found=new LinkedHashMap<>();
        try(var paths=Files.list(area(file).resolve("blobs"))) {
            for(Path path:paths.filter(Files::isRegularFile).sorted().toList())found.put(path,Files.readAllBytes(path));
        }
        return found;
    }
    private static void same(ObjectNode expected,Path file,String label)throws IOException {
        check(expected.equals(HarnessStateStore.read(file)),label+" static read");
        check(expected.equals(HarnessStateStore.open(file).read()),label+" reopened session");
    }
    private static void rejected(Path file,String label)throws Exception {
        try {HarnessStateStore.read(file);throw new AssertionError(label+": static reader accepted corruption");}
        catch(IOException expected) { }
        try {HarnessStateStore.open(file).read();throw new AssertionError(label+": session accepted corruption");}
        catch(IOException expected) { }
    }
    private static ObjectNode fixture() {
        ObjectNode jobs=obj();
        for(int i=0;i<64;i++)jobs.set("history/"+i,obj("request_id","history/"+i,"phase","visible",
                "unknown_job",obj("null",null,"中文","旧历史😀","long",Long.MAX_VALUE),
                "raw_model_history",("历史原文"+i+" ").repeat(2048),
                "sync_receipt",obj("message_id","old-message-"+i,"seq",i+1,"created",true)));
        jobs.set("active/../请求",obj("request_id","active/../请求","phase","syncing",
                "reply_client_message_id","permanent-reply-key","sync_body",obj("client_message_id","permanent-reply-key","text","当前回复")));
        return obj("customers",obj("local/../客户",obj("customer_id","local/../客户","messages",new JsonNode[]{obj("text","中文历史😀")},"jobs",obj())),
                "business_customers",obj("scope/../业务",obj("customer_id","1","scope","scope/../业务","jobs",jobs,
                        "reception_runs",obj("conversation",obj("sop_run_id","retained-run","unknown_state",null)),
                        "unknown_customer",obj("long",Long.MAX_VALUE,"values",new Object[]{null,true,false,1.25,"中文"}))),
                "creates",obj("creation-request",obj("customer_id","local/../客户")),
                "unknown_root",obj("history",new Object[]{null,true,false,"中文😀",Long.MAX_VALUE}),"deleted_root","remove me");
    }
    private static void migrationAndChanges(Path root)throws Exception {
        Path file=root.resolve("state.json");ObjectNode expected=fixture();
        HarnessStateStore.write(file,expected);byte[] legacy=Files.readAllBytes(file);
        HarnessStateStore.Session session=HarnessStateStore.open(file);
        check(expected.equals(session.read()),"legacy session load preserves every field");
        session.write(expected);
        check(Files.isRegularFile(manifest(file)),"first incremental commit publishes manifest");
        check(Arrays.equals(legacy,Files.readAllBytes(file)),"migration leaves legacy bytes untouched");
        same(expected,file,"migration semantic roundtrip including unknown fields");
        Map<Path,byte[]> originalBlobs=blobs(file);
        FileTime sentinel=FileTime.fromMillis(1_000_000_000_000L);
        for(Path path:originalBlobs.keySet())Files.setLastModifiedTime(path,sentinel);
        ObjectNode business=(ObjectNode)expected.path("business_customers").path("scope/../业务");
        ObjectNode active=(ObjectNode)business.path("jobs").path("active/../请求");
        ObjectNode officialReceipt=obj("message_id","official-once","seq",65,"created",true,"unknown_receipt",null);
        active.put("phase","visible");active.set("sync_receipt",officialReceipt);
        session.write(expected);
        same(expected,file,"single active job commit");
        Map<Path,byte[]> afterBlobs=blobs(file);long newBytes=0;int newCount=0;
        for(var entry:originalBlobs.entrySet()) {
            check(Files.exists(entry.getKey()),"old immutable blob retained");
            check(Arrays.equals(entry.getValue(),Files.readAllBytes(entry.getKey())),"old immutable blob bytes retained");
            check(Files.getLastModifiedTime(entry.getKey()).equals(sentinel),"history blob not rewritten for active job");
        }
        for(var entry:afterBlobs.entrySet())if(!originalBlobs.containsKey(entry.getKey())){newBytes+=entry.getValue().length;newCount++;}
        check(newCount>0&&newBytes<legacy.length/10,"one changed job writes a small fraction of complete history");
        byte[] committedManifest=Files.readAllBytes(manifest(file));
        session.write(expected);
        check(Arrays.equals(committedManifest,Files.readAllBytes(manifest(file))),"unchanged save leaves manifest bytes stable");
        check(blobs(file).keySet().equals(afterBlobs.keySet()),"unchanged save creates no extra blobs");
        ((ObjectNode)business.path("jobs")).remove("history/0");business.remove("unknown_customer");
        expected.remove("deleted_root");((ObjectNode)expected.path("customers")).remove("local/../客户");
        expected.set("future_root",obj("unknown",null,"long",Long.MIN_VALUE));
        session.write(expected);same(expected,file,"field job and customer deletions");
        check(HarnessStateStore.read(file).path("business_customers").path("scope/../业务").path("jobs").path("active/../请求")
                .path("sync_receipt").equals(officialReceipt),"official delivery receipt survives changes and reopen");
        check(Arrays.equals(legacy,Files.readAllBytes(file)),"all incremental commits leave rollback source unchanged");
        Files.writeString(area(file).resolve("manifest.json.tmp"),"{incomplete manifest");
        Files.writeString(area(file).resolve("blobs").resolve("orphan.json"),"{incomplete blob");
        same(expected,file,"uncommitted temporary and orphan files ignored");
        System.out.println("PASS incremental migration/history: legacy_bytes="+legacy.length+" changed_blob_bytes="+newBytes+" new_blobs="+newCount);
    }
    private static void corruptionIsClosed(Path root)throws Exception {
        Path file=root.resolve("closed.json");ObjectNode old=obj("customers",obj(),"creates",obj(),"legacy_only","must not return after committed corruption");
        HarnessStateStore.write(file,old);ObjectNode latest=old.deepCopy();latest.set("receipt",obj("message_id","new-message"));
        HarnessStateStore.open(file).write(latest);same(latest,file,"new receipt before corruption");
        String manifestText=Files.readString(manifest(file));Path referenced=null;
        for(Path candidate:blobs(file).keySet()) {
            String name=candidate.getFileName().toString(),hash=name.replace(".json","");
            if(manifestText.contains(name)||manifestText.contains(hash)){referenced=candidate;break;}
        }
        check(referenced!=null,"manifest references content addressed blob");
        byte[] content=Files.readAllBytes(referenced);Files.delete(referenced);
        rejected(file,"missing committed blob never falls back to legacy");
        Files.write(referenced,content);same(latest,file,"missing blob restored");
        Files.writeString(referenced,"{}");rejected(file,"valid JSON with wrong committed hash rejected");
        Files.write(referenced,content);same(latest,file,"corrupt blob restored");
        byte[] manifestBytes=Files.readAllBytes(manifest(file));Files.writeString(manifest(file),"{incomplete");
        rejected(file,"bad manifest never falls back to legacy");
        Files.write(manifest(file),manifestBytes);same(latest,file,"manifest restored");
        check(Files.exists(area(file).resolve("format")),"durable format marker distinguishes committed storage");
        Files.delete(manifest(file));rejected(file,"missing committed manifest with marker never falls back to legacy");
        Files.write(manifest(file),manifestBytes);same(latest,file,"missing manifest restored");
    }
    public static final class UnserializableEvidence {
        public String getValue() {throw new IllegalStateException("isolated serialization failure");}
    }
    private static void failedCommitKeepsOldState(Path root)throws Exception {
        Path file=root.resolve("failed.json");
        ObjectNode committed=obj("customers",obj(),"business_customers",obj("one",obj("jobs",obj("request",obj("phase","syncing",
                "sync_body",obj("client_message_id","same-delivery-key","text","已保存正文"))))),"creates",obj(),"first_root","old");
        HarnessStateStore.Session session=HarnessStateStore.open(file);session.write(committed);
        byte[] before=Files.readAllBytes(manifest(file));ObjectNode incomplete=committed.deepCopy();
        incomplete.put("first_root","new before job serialization");
        ObjectNode job=(ObjectNode)incomplete.path("business_customers").path("one").path("jobs").path("request");
        job.set("unserializable",new POJONode(new UnserializableEvidence()));
        try {session.write(incomplete);throw new AssertionError("incomplete serialization unexpectedly committed");}
        catch(IOException expected) { }
        check(Arrays.equals(before,Files.readAllBytes(manifest(file))),"failed save leaves committed manifest byte-identical");
        same(committed,file,"failed multi-blob save exposes only prior complete state");
        job.remove("unserializable");job.put("phase","visible");job.set("sync_receipt",obj("message_id","confirmed-once"));
        session.write(incomplete);same(incomplete,file,"retry after failed commit preserves all intended changes");
    }
    private static void interruptedCallerStillPersists(Path root)throws Exception {
        Path file=root.resolve("interrupt.json");HarnessStateStore.Session session=HarnessStateStore.open(file);
        ObjectNode first=obj("customers",obj(),"creates",obj(),"receipt",obj("message_id","before-interruption"));
        session.write(first);ObjectNode next=first.deepCopy();next.set("receipt",obj("message_id","after-interruption"));
        AtomicReference<Throwable> failure=new AtomicReference<>();AtomicBoolean flagRetained=new AtomicBoolean();
        Thread alreadyInterrupted=new Thread(()->{
            Thread.currentThread().interrupt();
            try {HarnessStateStore.open(file).write(next);flagRetained.set(Thread.currentThread().isInterrupted());}
            catch(Throwable error){failure.set(error);}
        },"isolated-already-interrupted-state-writer");
        alreadyInterrupted.start();alreadyInterrupted.join(10_000);
        check(!alreadyInterrupted.isAlive()&&failure.get()==null,"pre-interrupted caller completes durable commit: "+failure.get());
        check(flagRetained.get(),"state persistence retains caller interrupt flag");same(next,file,"pre-interrupted caller receipt retained");
        ObjectNode large=next.deepCopy();large.put("large_evidence","中断期间完整保存".repeat(524288));
        CountDownLatch entering=new CountDownLatch(1);flagRetained.set(false);
        Thread interruptedDuringWrite=new Thread(()->{
            entering.countDown();
            try {HarnessStateStore.open(file).write(large);flagRetained.set(Thread.currentThread().isInterrupted());}
            catch(Throwable error){failure.set(error);}
        },"isolated-interrupted-during-state-write");
        interruptedDuringWrite.start();check(entering.await(2,TimeUnit.SECONDS),"large state writer entered");
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(10);
        while(interruptedDuringWrite.isAlive()&&System.nanoTime()<deadline){interruptedDuringWrite.interrupt();Thread.sleep(1);}
        interruptedDuringWrite.join(1000);
        check(!interruptedDuringWrite.isAlive()&&failure.get()==null,"concurrent cancellation cannot abort durable commit: "+failure.get());
        check(flagRetained.get(),"concurrent cancellation flag remains visible after durable commit");
        same(large,file,"cancellation during large write retains complete state");
    }
    public static void main(String[] args)throws Exception {
        Path root=Files.createTempDirectory("harness-incremental-state-");
        try {
            check(HarnessStateStore.open(root.resolve("new.json")).read()==null,"absent state has no invented records");
            migrationAndChanges(root);corruptionIsClosed(root);failedCommitKeepsOldState(root);interruptedCallerStillPersists(root);
            System.out.println("HarnessIncrementalStateStoreContractCheck passed: legacy retention; unknown-field roundtrip; immutable history; incremental writes; deletion; receipt recovery; orphan tolerance; fail-closed corruption; failed-commit recovery; interrupt-safe synchronous commits.");
        } finally {
            try(var paths=Files.walk(root)){for(Path path:paths.sorted(Comparator.reverseOrder()).toList())Files.delete(path);}
        }
    }
}
