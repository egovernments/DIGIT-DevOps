// Writes Trino's file-authenticator password file from TRINO_USER and
// TRINO_PASSWORD, plus TRINO_ANALYTICS_USER and TRINO_ANALYTICS_PASSWORD
// when both are set (sdip-analytics' own account), in the PBKDF2 form Trino 484 reads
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
        String lines = line(System.getenv("TRINO_USER"), System.getenv("TRINO_PASSWORD"), "TRINO_USER", "TRINO_PASSWORD");
        String analyticsUser = System.getenv("TRINO_ANALYTICS_USER");
        String analyticsPassword = System.getenv("TRINO_ANALYTICS_PASSWORD");
        if (analyticsUser != null && !analyticsUser.isEmpty() && analyticsPassword != null && !analyticsPassword.isEmpty()) {
            if (analyticsUser.equals(System.getenv("TRINO_USER"))) {
                throw new IllegalArgumentException("TRINO_ANALYTICS_USER must differ from TRINO_USER");
            }
            lines += line(analyticsUser, analyticsPassword, "TRINO_ANALYTICS_USER", "TRINO_ANALYTICS_PASSWORD");
        }
        Files.writeString(Path.of(args[0]), lines);
    }

    private static String line(String user, String password, String userVar, String passwordVar) throws Exception {
        if (user == null || user.isEmpty() || user.contains(":") || user.contains("\n")) {
            throw new IllegalArgumentException(userVar + " must be set and must not contain ':' or a newline");
        }
        if (password == null || password.isEmpty()) {
            throw new IllegalArgumentException(passwordVar + " must be set");
        }
        int iterations = 100_000;
        byte[] salt = new byte[16];
        new SecureRandom().nextBytes(salt);
        PBEKeySpec spec = new PBEKeySpec(password.toCharArray(), salt, iterations, 256);
        byte[] hash = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1").generateSecret(spec).getEncoded();
        HexFormat hex = HexFormat.of();
        return user + ":" + iterations + ":" + hex.formatHex(salt) + ":" + hex.formatHex(hash) + "\n";
    }
}
