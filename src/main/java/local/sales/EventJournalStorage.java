package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.io.UncheckedIOException;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.FileTime;
import java.util.BitSet;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.BiPredicate;
import java.util.function.Supplier;

/** JSONL is authoritative. The replaceable disk index contains metadata and byte offsets only. */
final class EventJournalStorage {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final int FORMAT = 1;
    private static final int FILTER_BITS=1<<19;
    record Entry(long seq, long offset, int length, String id, String conversation, String request,
                 String type, String created, String observed) {}
    private static final class Log {
        final Path file, index;
        long count, bytes, indexBytes;
        FileTime modified,indexModified;
        boolean dirty;
        Log(Path file, Path index) { this.file=file; this.index=index; }
    }
    private final Path directory, indexes;
    private final Map<String, Log> customers = new HashMap<>();
    // At most 1 MiB of negative-lookup filters. Positive results still check exact disk IDs.
    private final Map<String,BitSet> idFilters=new LinkedHashMap<>(16,.75f,true) {
        protected boolean removeEldestEntry(Map.Entry<String,BitSet> eldest){return size()>16;}
    };

    private static boolean filter(BitSet bits,String id,boolean add) {
        int first=id.hashCode(),second=Integer.rotateLeft(first,13)^0x9e3779b9;
        for(int i=0;i<4;i++) {
            int bit=(first+i*second)&(FILTER_BITS-1);
            if(add)bits.set(bit);else if(!bits.get(bit))return false;
        }
        return true;
    }

    EventJournalStorage(Path directory) throws IOException {
        this.directory=directory; indexes=directory.resolve(".event-index");
        Files.createDirectories(indexes);
        try (var files=Files.newDirectoryStream(directory, "*.jsonl")) {
            for (Path file:files) {
                String cid=file.getFileName().toString().replaceFirst("\\.jsonl$", "");
                customers.put(cid,rebuild(cid,file));
            }
        }
    }

    private static String decode(byte[] bytes) throws IOException {
        return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString();
    }
    private static final class Lines implements AutoCloseable {
        final BufferedInputStream input;
        long offset;
        Lines(Path file)throws IOException {input=new BufferedInputStream(Files.newInputStream(file),65536);}
        byte[] next()throws IOException {
            ByteArrayOutputStream line=new ByteArrayOutputStream();int value;
            while((value=input.read())!=-1) {
                offset++;
                if(value=='\n')return line.toByteArray();
                if(value=='\r') {
                    input.mark(1);int following=input.read();
                    if(following=='\n')offset++;else input.reset();
                    return line.toByteArray();
                }
                line.write(value);
            }
            return line.size()==0?null:line.toByteArray();
        }
        public void close()throws IOException {input.close();}
    }
    private static ObjectNode row(String text) throws IOException {
        if(!(JSON.readTree(text) instanceof ObjectNode value))throw new IOException("Invalid event object");
        return value;
    }
    private static Entry entry(ObjectNode row,long offset,int length) {
        return new Entry(row.path("seq").asLong(),offset,length,row.path("id").asText(),
                row.path("conversation_id").asText(),row.path("request_id").asText(),
                row.path("type").asText(),row.path("created_at").asText(),row.path("observed_at").asText());
    }
    private static void string(DataOutputStream output,String value) throws IOException {
        byte[] bytes=value.getBytes(StandardCharsets.UTF_8);output.writeInt(bytes.length);output.write(bytes);
    }
    private static String string(DataInputStream input) throws IOException {
        int length=input.readInt();
        if(length<0||length>input.available())throw new IOException("Invalid event index string");
        byte[] bytes=input.readNBytes(length);
        if(bytes.length!=length)throw new IOException("Incomplete event index");
        return new String(bytes,StandardCharsets.UTF_8);
    }
    private static void write(DataOutputStream output,Entry e) throws IOException {
        output.writeLong(e.seq);output.writeLong(e.offset);output.writeInt(e.length);
        for(String value:new String[]{e.id,e.conversation,e.request,e.type,e.created,e.observed})string(output,value);
    }
    private static Entry read(DataInputStream input) throws IOException {
        return new Entry(input.readLong(),input.readLong(),input.readInt(),string(input),string(input),string(input),string(input),string(input),string(input));
    }
    private Log rebuild(String cid,Path file) throws IOException {
        Log log=new Log(file,indexes.resolve(file.getFileName()+".idx"));
        BitSet ids=new BitSet(FILTER_BITS);
        Path temporary=Files.createTempFile(indexes,".building-",".tmp");
        try {
            try(var output=new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(temporary)))) {
                output.writeInt(FORMAT);
                if(Files.exists(file))try(var input=new Lines(file)) {
                    long offset;byte[] bytes;
                    while((bytes=input.next())!=null) {
                        offset=log.bytes;log.bytes=input.offset;
                        String text=decode(bytes);
                        if(text.isBlank())continue;
                        ObjectNode row=row(text);
                        if(!row.path("customer_id").asText().equals(cid)||row.path("seq").asLong()!=log.count+1)
                            throw new IOException("事件日志归属或序号无效："+file);
                        Entry e=entry(row,offset,bytes.length);write(output,e);filter(ids,e.id,true);log.count++;
                    }
                    log.bytes=input.offset;
                }
            }
            Files.move(temporary,log.index,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
            log.indexBytes=Files.size(log.index);log.indexModified=Files.getLastModifiedTime(log.index);
            log.modified=Files.exists(file)?Files.getLastModifiedTime(file):null;
            idFilters.put(cid,ids);return log;
        } finally { Files.deleteIfExists(temporary); }
    }
    private Log current(String cid) throws IOException {
        Log log=customers.get(cid);
        if(log!=null&&log.bytes>0&&!Files.exists(log.file))throw new IOException("Event journal is missing: "+log.file);
        if(log!=null&&(log.dirty||(Files.exists(log.file)?Files.size(log.file):0)!=log.bytes
                ||Files.exists(log.file)&&!Files.getLastModifiedTime(log.file).equals(log.modified)
                ||!Files.exists(log.index)||Files.size(log.index)!=log.indexBytes
                ||!Files.getLastModifiedTime(log.index).equals(log.indexModified))) {
            log=rebuild(cid,log.file);customers.put(cid,log);
        }
        return log;
    }
    synchronized long lastSeq(String cid) {
        try { Log log=current(cid);return log==null?0:log.count; }
        catch(IOException failure){throw new UncheckedIOException(failure);}
    }
    synchronized boolean containsId(String cid,String id) {
        try {
            if(current(cid)==null)return false;
            BitSet ids=idFilters.get(cid);boolean[] found={false};
            if(ids==null) {
                BitSet rebuilt=new BitSet(FILTER_BITS);
                scan(cid,(e,body)->{filter(rebuilt,e.id,true);if(e.id.equals(id))found[0]=true;return true;});
                idFilters.put(cid,rebuilt);return found[0];
            }
            if(!filter(ids,id,false))return false;
            scan(cid,(e,body)->{found[0]=e.id.equals(id);return !found[0];});return found[0];
        } catch(IOException failure){throw new UncheckedIOException(failure);}
    }
    synchronized void append(String cid,ObjectNode row) {
        try {
            Log log=current(cid);
            if(log==null){log=rebuild(cid,directory.resolve(cid+".jsonl"));customers.put(cid,log);}
            if(row.path("seq").asLong()!=log.count+1)throw new IOException("Event sequence changed before append");
            boolean separator=false;
            if(log.bytes>0)try(var input=new RandomAccessFile(log.file.toFile(),"r")) {
                input.seek(log.bytes-1);int last=input.read();separator=last!='\n'&&last!='\r';
            }
            long offset=log.bytes+(separator?1:0);
            byte[] encoded=JSON.writeValueAsBytes(row);
            try(var output=Files.newOutputStream(log.file,StandardOpenOption.CREATE,StandardOpenOption.APPEND)) {
                if(separator)output.write('\n');output.write(encoded);output.write('\n');
            }
            // JSONL has committed. A derived-index failure must not report that event as unsaved.
            log.count++;log.bytes=Files.size(log.file);log.modified=Files.getLastModifiedTime(log.file);
            BitSet ids=idFilters.get(cid);if(ids!=null)filter(ids,row.path("id").asText(),true);
            log.dirty=true;
            try(var output=new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(log.index,StandardOpenOption.APPEND)))) {
                write(output,entry(row,offset,encoded.length));
            } catch(IOException indexFailure) {
                System.err.println("Event journal committed; derived index will be rebuilt before its next read.");return;
            }
            log.indexBytes=Files.size(log.index);log.indexModified=Files.getLastModifiedTime(log.index);log.dirty=false;
        } catch(IOException failure){throw new UncheckedIOException(failure);}
    }
    /** Each visitor sees metadata; body parsing happens only if it asks for that record. */
    synchronized void scan(String cid,BiPredicate<Entry,Supplier<ObjectNode>> visitor) {
        try {
            Log log=current(cid);if(log==null||log.count==0)return;
            // Freeze the boundary: a recovery callback may append new records reentrantly.
            long count=log.count;
            try(var metadata=new DataInputStream(new BufferedInputStream(Files.newInputStream(log.index)));
                var body=new RandomAccessFile(log.file.toFile(),"r")) {
                if(metadata.readInt()!=FORMAT)throw new IOException("Invalid event index format");
                for(long i=0;i<count;i++) {
                    Entry e=read(metadata);
                    if(!visitor.test(e,()->{
                        try {
                            if(e.length<0||e.offset<0||e.length>body.length()-e.offset)throw new IOException("Invalid event index offset");
                            body.seek(e.offset);byte[] bytes=new byte[e.length];body.readFully(bytes);ObjectNode value=row(decode(bytes));
                            if(value.path("seq").asLong()!=e.seq||!value.path("customer_id").asText().equals(cid))
                                throw new IOException("Event index does not match journal");
                            if(!entry(value,e.offset,e.length).equals(e))throw new IOException("Event index metadata does not match journal");
                            return value;
                        } catch(IOException failure){throw new UncheckedIOException(failure);}
                    }))break;
                }
            }
        } catch(IOException failure){throw new UncheckedIOException(failure);}
    }
}
