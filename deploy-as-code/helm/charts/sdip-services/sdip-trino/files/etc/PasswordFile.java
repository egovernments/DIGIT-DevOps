// Writes Trino's file-authenticator password file from TRINO_USER and
// TRINO_PASSWORD, in the PBKDF2 form Trino 484 reads
// (plugin/trino-password-authenticators, EncryptionUtil):
//   <user>:<iterations>:<salt hex>:<hash hex>, PBKDF2WithHmacSHA1.
// Run with the image's JDK: java PasswordFile.java <output file>
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.SecureRandom;
import java.util.HexFormat;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

public class PasswordFile {
    public static void main(String[] args) throws Exception {
        String user = System.getenv("TRINO_USER");
        String password = System.getenv("TRINO_PASSWORD");
        if (user == null || user.isEmpty() || user.contains(":") || user.contains("\n")) {
            throw new IllegalArgumentException("TRINO_USER must be set and must not contain ':' or a newline");
        }
        if (password == null || password.isEmpty()) {
            throw new IllegalArgumentException("TRINO_PASSWORD must be set");
        }
        int iterations = 100_000;
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        PBEKeySpec spec = new PBEKeySpec(password.toCharArray(), salt, iterations, 256);
        byte[] hash = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1").generateSecret(spec).getEncoded();
        HexFormat hex = HexFormat.of();
        Files.writeString(Path.of(args[0]),
                user + ":" + iterations + ":" + hex.formatHex(salt) + ":" + hex.formatHex(hash) + "\n");
    }
}
