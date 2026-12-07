package observer_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestSSMTicketPattern(t *testing.T) {
	const alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.,:{}+\" -"
	for _, name := range []string{"ssm-guarded.json", "ssm-document.json"} {
		t.Run(name, func(t *testing.T) {
			raw, err := os.ReadFile(filepath.Join("..", "deploy", "remote-observer", name))
			if err != nil {
				t.Fatal(err)
			}
			var doc struct {
				Parameters map[string]struct{ AllowedPattern string }
			}
			if err := json.Unmarshal(raw, &doc); err != nil {
				t.Fatal(err)
			}
			pattern, err := regexp.Compile(doc.Parameters["Ticket"].AllowedPattern)
			if err != nil {
				t.Fatal(err)
			}
			for _, n := range []int{0, 1, 999, 1000, 1001, 1023, 1024, 1025} {
				want := n >= 1 && n <= 1024
				if pattern.MatchString(strings.Repeat("a", n)) != want {
					t.Errorf("length %d: want match=%t", n, want)
				}
			}
			// A 1024-character ticket exercises both character classes with
			// no flexibility in where the first repetition ends.
			for _, offset := range []int{0, 999, 1000, 1023} {
				for _, ch := range append(asciiRunes(), 'é', '中', '\u2028') {
					value := strings.Repeat("a", offset) + string(ch) + strings.Repeat("a", 1023-offset)
					want := strings.ContainsRune(alphabet, ch)
					if pattern.MatchString(value) != want {
						t.Errorf("%U at offset %d: want match=%t", ch, offset, want)
					}
				}
			}
		})
	}
}

func asciiRunes() []rune {
	chars := make([]rune, 128)
	for i := range chars {
		chars[i] = rune(i)
	}
	return chars
}
