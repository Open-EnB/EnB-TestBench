// Earth & Beyond client (reconstruction)
/*
** d3d8shot_panel_guard.h: the pure checks of the web panel capture's fail-closed guard (d3d8shot_panel.c), kept
** apart so tools/harness/test_panelhost.py can compile and test them on the host (clang-cl). No Windows header is
** needed. C89 for VC6.
**
**   Pn_Loopback_Name(s)     1 for NULL (no node name), 'localhost' in ASCII of any case, or a dotted quad
**                           127.A.B.C (four parts, each 1 to 3 ASCII digits, no leading zero, 0..255); else 0
**   Pn_Loopback_NameW(s)    the same for a UTF-16 name; any character >= 0x80 is refused (no best-fit folding)
**   Pn_Loopback_Addr(a, n)  1 for an AF_INET sockaddr in 127.0.0.0/8 or an AF_INET6 one at ::1, of length n; else 0
**   Pn_Proxy_Valid(s)       1 for '127.A.B.C:PORT' (the quad as above, PORT 1..65535, no leading zero); else 0
*/
#ifndef D3D8SHOT_PANEL_GUARD_H
#define D3D8SHOT_PANEL_GUARD_H

#define PN_AF_INET 2
#define PN_AF_INET6 23			/* Windows' value */

/* the dotted quad 127.A.B.C in s[0..n); 1 if it is one */
static int Pn_Quad127(const char *s, int n)
{
	int part = 0, digits = 0, value = 0, first = 0, i;
	for (i = 0; i <= n; i++) {
		char c = i < n ? s[i] : '.';
		if (c >= '0' && c <= '9') {
			if (digits == 1 && value == 0) return 0;		/* a leading zero */
			if (++digits > 3) return 0;
			value = value * 10 + (c - '0');
		} else if (c == '.') {
			if (!digits || value > 255) return 0;
			if (part == 0) first = value;
			part++, digits = 0, value = 0;
		} else return 0;
	}
	return part == 4 && first == 127;
}

static int Pn_Lower_Is(const char *s, const char *word)
{
	for (; *s && *word; s++, word++) {
		char c = *s;
		if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
		if (c != *word) return 0;
	}
	return *s == 0 && *word == 0;
}

static int Pn_Loopback_Name(const char *s)
{
	int n = 0;
	if (!s) return 1;
	while (s[n]) {
		if ((unsigned char)s[n] >= 0x80 || n > 255) return 0;
		n++;
	}
	return Pn_Lower_Is(s, "localhost") || Pn_Quad127(s, n);
}

static int Pn_Loopback_NameW(const unsigned short *s)
{
	char a[257];
	int n;
	if (!s) return 1;
	for (n = 0; s[n]; n++) {
		if (s[n] >= 0x80 || n >= 256) return 0;
		a[n] = (char)s[n];
	}
	a[n] = 0;
	return Pn_Loopback_Name(a);
}

static int Pn_Loopback_Addr(const unsigned char *a, int n)
{
	int family, i;
	if (!a || n < 2) return 0;
	family = a[0] | (a[1] << 8);
	if (family == PN_AF_INET) return n >= 16 && a[4] == 127;
	if (family == PN_AF_INET6) {
		if (n < 24) return 0;
		for (i = 8; i < 23; i++) if (a[i]) return 0;
		return a[23] == 1;
	}
	return 0;
}

static int Pn_Proxy_Valid(const char *s)
{
	int colon = -1, n, i, port = 0;
	if (!s) return 0;
	for (n = 0; s[n]; n++) if (s[n] == ':') colon = n;
	if (colon < 0 || colon == n - 1 || n - colon - 1 > 5) return 0;
	if (s[colon + 1] == '0') return 0;
	for (i = colon + 1; i < n; i++) {
		if (s[i] < '0' || s[i] > '9') return 0;
		port = port * 10 + (s[i] - '0');
	}
	return port >= 1 && port <= 65535 && Pn_Quad127(s, colon);
}

#endif
