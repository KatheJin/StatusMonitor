import java.util.regex.Pattern;

// The deployment workflow supplies one JSON-decoded allowedPattern per document.
class SsmTicketPatternCheck {
    public static void main(String[] patterns) {
        if (patterns.length != 2) throw new AssertionError("Expected both SSM documents");
        for (String expression : patterns) {
            Pattern pattern = Pattern.compile(expression);
            for (int n : new int[] {0, 1, 1000, 1001, 1024, 1025}) {
                if (pattern.matcher("a".repeat(n)).matches() != (n >= 1 && n <= 1024))
                    throw new AssertionError("Unexpected match at length " + n);
            }
            for (String forbidden : new String[] {"\n", "\r", "\t", "\\", "$", ";", "中"}) {
                if (pattern.matcher("a".repeat(1023) + forbidden).matches())
                    throw new AssertionError("Accepted a forbidden character");
            }
        }
    }
}
