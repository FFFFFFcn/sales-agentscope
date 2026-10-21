package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.channels.FileChannel;
import java.nio.ByteBuffer;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Synchronous immutable shards, committed by one durable atomic manifest replacement. */
final class HarnessStateStore {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String FORMAT="harness-state-shards-v1";
    // Generation may be interrupted by a newer message. Its durable cancellation/receipt must still commit.
    private static final java.util.concurrent.ExecutorService DISK=java.util.concurrent.Executors.newSingleThreadExecutor(task->{
        Thread thread=new Thread(task,"harness-state-disk");thread.setDaemon(true);return thread;
    });
    @FunctionalInterface private interface DiskCall<T>{T run()throws IOException;}
    private static <T>T onDisk(DiskCall<T> call)throws IOException {
        try {
            return java.util.concurrent.CompletableFuture.supplyAsync(()->{
                try{return call.run();}catch(IOException failure){throw new java.io.UncheckedIOException(failure);}
            },DISK).join();
        } catch(java.util.concurrent.CompletionException failure) {
            if(failure.getCause() instanceof java.io.UncheckedIOException io)throw io.getCause();
            throw failure;
        }
    }

    static Session open(Path file) { return new Session(file); }

    static ObjectNode read(Path file) throws IOException {
        ObjectNode state=open(file).read();
        if(state==null)throw new java.nio.file.NoSuchFileException(file.toString());
        return state;
    }

    static void write(Path file, ObjectNode state) throws IOException {
        Path target=file.toAbsolutePath(),directory=target.getParent();Files.createDirectories(directory);
        Path temp=Files.createTempFile(directory,".state-export-",".tmp");
        try {
            try(var output=new java.io.FileOutputStream(temp.toFile())) {
                JSON.writerWithDefaultPrettyPrinter().without(com.fasterxml.jackson.core.JsonGenerator.Feature.AUTO_CLOSE_TARGET).writeValue(output,state);
                output.flush();output.getFD().sync();
            }
            Files.move(temp,target,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);forceDirectory(directory);
        } finally {Files.deleteIfExists(temp);}
    }

    private static ObjectNode object(JsonNode node) throws IOException {
        if(!(node instanceof ObjectNode value))throw new IOException("Invalid Harness state object");
        return value;
    }
    private static String sha(byte[] bytes) {
        try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));}
        catch(java.security.NoSuchAlgorithmException impossible){throw new AssertionError(impossible);}
    }
    private static void forceDirectory(Path directory) throws IOException {
        try(var channel=FileChannel.open(directory,StandardOpenOption.READ)){channel.force(true);}
    }
    private static void atomic(Path file,byte[] bytes) throws IOException {
        Path target=file.toAbsolutePath(),directory=target.getParent();Files.createDirectories(directory);
        Path temp=Files.createTempFile(directory,".state-",".tmp");
        try {
            try(var channel=FileChannel.open(temp,StandardOpenOption.WRITE)) {
                ByteBuffer buffer=ByteBuffer.wrap(bytes);while(buffer.hasRemaining())channel.write(buffer);channel.force(true);
            }
            Files.move(temp,target,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);forceDirectory(directory);
        } finally {Files.deleteIfExists(temp);}
    }

    static final class Session {
        private final Path file,directory,blobs,manifest,marker;
        private record Part(JsonNode snapshot,String reference) {}
        private Map<List<String>,Part> committed=new HashMap<>();
        private ObjectNode committedManifest;
        private boolean loaded;
        private long commits;
        private volatile ObjectNode metrics=JSON.createObjectNode().put("format",FORMAT);
        Session(Path file) {
            this.file=file.toAbsolutePath();directory=this.file.resolveSibling(this.file.getFileName()+".state");
            blobs=directory.resolve("blobs");manifest=directory.resolve("manifest.json");marker=directory.resolve("format");
        }
        ObjectNode metrics(){return metrics.deepCopy();}
        synchronized ObjectNode read() throws IOException {
            return onDisk(this::readCommitted);
        }
        private ObjectNode readCommitted() throws IOException {
            if(Files.exists(manifest)) {
                ObjectNode doc=object(JSON.readTree(manifest.toFile()));
                if(!FORMAT.equals(doc.path("format").asText()))throw new IOException("Unsupported state manifest format");
                ObjectNode state=JSON.createObjectNode();Map<List<String>,Part> parts=new HashMap<>();
                for(var it=object(doc.path("fields")).fields();it.hasNext();) {
                    var e=it.next();state.set(e.getKey(),load(e.getValue(),List.of(e.getKey()),parts));
                }
                for(var it=object(doc.path("collections")).fields();it.hasNext();) {
                    var collection=it.next();String name=collection.getKey();
                    if(!List.of("customers","business_customers").contains(name)||state.has(name))throw new IOException("Invalid state collection");
                    ObjectNode customers=state.putObject(name);
                    for(var entries=object(collection.getValue()).fields();entries.hasNext();) {
                        var e=entries.next();ObjectNode descriptor=object(e.getValue());List<String> key=List.of(name,e.getKey());
                        if(descriptor.has("whole"))customers.set(e.getKey(),load(descriptor.path("whole"),key,parts));
                        else {
                            ObjectNode customer=object(load(descriptor.path("fields"),key,parts));
                            if(descriptor.has("jobs")) {
                                if(customer.has("jobs"))throw new IOException("Duplicate state jobs");
                                ObjectNode jobs=customer.putObject("jobs");
                                for(var tasks=object(descriptor.path("jobs")).fields();tasks.hasNext();) {
                                    var task=tasks.next();jobs.set(task.getKey(),load(task.getValue(),List.of(name,e.getKey(),task.getKey()),parts));
                                }
                            }
                            customers.set(e.getKey(),customer);
                        }
                    }
                }
                committed=parts;committedManifest=doc;loaded=true;return state;
            }
            if(Files.exists(marker))throw new IOException("State manifest missing; explicit recovery required");
            loaded=true;return Files.exists(file)?object(JSON.readTree(file.toFile())):null;
        }
        private JsonNode load(JsonNode ref,List<String> key,Map<List<String>,Part> parts) throws IOException {
            if(!ref.isTextual()||!ref.asText().matches("[a-f0-9]{64}"))throw new IOException("Invalid state blob reference");
            byte[] bytes=Files.readAllBytes(blobs.resolve(ref.asText()+".json"));
            if(!sha(bytes).equals(ref.asText()))throw new IOException("State blob checksum mismatch");
            JsonNode value=JSON.readTree(bytes);if(value==null)throw new IOException("Empty state blob");
            parts.put(key,new Part(value.deepCopy(),ref.asText()));return value;
        }
        private String save(JsonNode value,List<String> key,Map<List<String>,Part> next,long[] count) throws IOException {
            Part before=committed.get(key);
            if(before!=null&&before.snapshot.equals(value)){next.put(key,before);return before.reference;}
            byte[] bytes=JSON.writeValueAsBytes(value);String hash=sha(bytes);Path target=blobs.resolve(hash+".json");
            if(Files.exists(target)) {
                if(!sha(Files.readAllBytes(target)).equals(hash))throw new IOException("Existing state blob checksum mismatch");
            } else {atomic(target,bytes);count[0]+=bytes.length;}
            count[1]++;next.put(key,new Part(value.deepCopy(),hash));return hash;
        }
        synchronized void write(ObjectNode state) throws IOException {
            onDisk(()->{if(!loaded)readCommitted();writeCommitted(state);return null;});
        }
        private void writeCommitted(ObjectNode state) throws IOException {
            long start=System.nanoTime();
            // Retain the original complete legacy snapshot. Never overwrite history during migration.
            if(!Files.exists(file))HarnessStateStore.write(file,state);
            Files.createDirectories(blobs);forceDirectory(directory);forceDirectory(file.getParent());
            ObjectNode doc=JSON.createObjectNode().put("format",FORMAT),fields=doc.putObject("fields"),collections=doc.putObject("collections");
            Map<List<String>,Part> next=new HashMap<>();long[] count=new long[2];
            for(var it=state.fields();it.hasNext();) {
                var field=it.next();String name=field.getKey();
                if(List.of("customers","business_customers").contains(name)&&field.getValue() instanceof ObjectNode customers) {
                    ObjectNode entries=collections.putObject(name);
                    for(var entriesIterator=customers.fields();entriesIterator.hasNext();) {
                        var e=entriesIterator.next();List<String> key=List.of(name,e.getKey());ObjectNode descriptor=entries.putObject(e.getKey());
                        if(!(e.getValue() instanceof ObjectNode customer)){descriptor.put("whole",save(e.getValue(),key,next,count));continue;}
                        ObjectNode meta=JSON.createObjectNode();boolean split=customer.path("jobs") instanceof ObjectNode;
                        customer.fields().forEachRemaining(v->{if(!split||!v.getKey().equals("jobs"))meta.set(v.getKey(),v.getValue());});
                        descriptor.put("fields",save(meta,key,next,count));
                        if(split) {
                            ObjectNode jobs=descriptor.putObject("jobs");
                            for(var tasks=customer.path("jobs").fields();tasks.hasNext();) {
                                var task=tasks.next();jobs.put(task.getKey(),save(task.getValue(),List.of(name,e.getKey(),task.getKey()),next,count));
                            }
                        }
                    }
                } else fields.put(name,save(field.getValue(),List.of(name),next,count));
            }
            if(!doc.equals(committedManifest)) {
                byte[] bytes=JSON.writeValueAsBytes(doc);
                if(!Files.exists(marker))atomic(marker,FORMAT.getBytes(java.nio.charset.StandardCharsets.UTF_8));
                atomic(manifest,bytes);count[0]+=bytes.length;commits++;
            }
            committed=next;committedManifest=doc;
            metrics=JSON.createObjectNode().put("format",FORMAT).put("commits",commits).put("last_write_ms",(System.nanoTime()-start)/1_000_000.0)
                    .put("last_written_bytes",count[0]).put("last_changed_parts",count[1]);
        }
    }

    /** Read-only comparison and explicit export for maintenance and safe rollback. */
    public static void main(String[] args) throws Exception {
        if(args.length==3&&args[0].equals("compare")) {
            if(!read(Path.of(args[1])).equals(read(Path.of(args[2]))))throw new IOException("Logical state differs");
            System.out.println("{\"equal\":true}");return;
        }
        if(args.length==3&&args[0].equals("export")) {
            Path target=Path.of(args[2]).toAbsolutePath();
            if(Files.exists(target)||Files.exists(target.resolveSibling(target.getFileName()+".state")))throw new IOException("Export requires a new destination without a state sidecar");
            write(target,read(Path.of(args[1])));System.out.println("{\"exported\":true}");return;
        }
        if(args.length!=2||!args[0].equals("summary"))throw new IllegalArgumentException("summary <file> | compare <file> <file> | export <file> <new-file>");
        ObjectNode state=read(Path.of(args[1]));MessageDigest digest=MessageDigest.getInstance("SHA-256");
        try(var stream=new java.security.DigestOutputStream(java.io.OutputStream.nullOutputStream(),digest)){JSON.writeValue(stream,state);}
        long jobs=0;for(String field:List.of("customers","business_customers"))for(JsonNode customer:state.path(field))jobs+=customer.path("jobs").size();
        System.out.println(JSON.createObjectNode().put("logical_sha256",HexFormat.of().formatHex(digest.digest()))
                .put("customers",state.path("customers").size()).put("business_customers",state.path("business_customers").size()).put("jobs",jobs));
    }
}
