package local.sales;

import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.channels.OverlappingFileLockException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;

/** Process lifetime lock. Keep the lock file: unlinking it would permit split ownership. */
public final class InstanceLease implements AutoCloseable {
    private static final java.util.Set<Path> OWNED_DIRECTORIES = new java.util.HashSet<>();
    private final Path directory;
    private final FileChannel channel;
    private final FileLock lock;

    private InstanceLease(Path directory, FileChannel channel, FileLock lock) {
        this.directory = directory;
        this.channel = channel;
        this.lock = lock;
    }

    public static synchronized InstanceLease acquire(Path stateDirectory) throws IOException {
        Files.createDirectories(stateDirectory);
        Path directory = stateDirectory.toRealPath();
        // Closing a second descriptor can release process-owned POSIX locks. Reject it before opening.
        if (OWNED_DIRECTORIES.contains(directory)) throw new IOException("Another Harness instance owns this state directory");
        FileChannel channel = FileChannel.open(directory.resolve("runtime.lock"),
                StandardOpenOption.CREATE, StandardOpenOption.WRITE);
        try {
            FileLock lock = channel.tryLock();
            if (lock == null) throw new IOException("Another Harness process owns this state directory");
            OWNED_DIRECTORIES.add(directory);
            return new InstanceLease(directory, channel, lock);
        } catch (OverlappingFileLockException failure) {
            channel.close();
            throw new IOException("Another Harness instance owns this state directory", failure);
        } catch (IOException | RuntimeException failure) {
            channel.close();
            throw failure;
        }
    }

    @Override public void close() throws IOException {
        synchronized (InstanceLease.class) {
            if (!channel.isOpen()) return;
            try { if (lock.isValid()) lock.release(); }
            finally {
                try { channel.close(); }
                finally { OWNED_DIRECTORIES.remove(directory); }
            }
        }
    }
}
