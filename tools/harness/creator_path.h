/* The Character and Starship Creator's path mapping of the d3d8shot proxy (D3D8SHOT_CREATOR_DIR, d3d8shot.c), kept
   apart so it is unit-tested (tools/testserver's testserver_creator_test, tools/test_testserver.py). Plain C (VC6
   builds the proxy): no Windows types.

   Creator_Map(dir, name, out, size): NAME is a Creator path when it holds '\Character and Starship Creator\' (any
   case). Its leaf, what follows that folder, then goes into DIR: out = DIR\leaf. The folder holds only flat
   Avatar<N>.dat files, so a leaf that is empty, '.' or '..', or that holds '\', '/' or ':' (another folder, a drive,
   a stream) is refused, as is a result that does not fit: out is then "" (an open or delete of "" fails), never the
   machine's path and never a path outside DIR.
   Returns CREATOR_NOT (not a Creator path: out untouched, use NAME), CREATOR_MAPPED, or CREATOR_REFUSED. */
#ifndef CREATOR_PATH_H
#define CREATOR_PATH_H

#include <stddef.h>
#include <stdio.h>
#include <string.h>

#define CREATOR_NOT 0
#define CREATOR_MAPPED 1
#define CREATOR_REFUSED -1

static const char Creator_Key[] = "\\character and starship creator\\";

static int Creator_Lower(int c) { return c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c; }

/* the leaf after the Creator folder in NAME, or NULL when NAME is not a Creator path */
static const char *Creator_Leaf(const char *name)
{
	size_t n = sizeof(Creator_Key) - 1, i, k;
	if (!name) return NULL;
	for (i = 0; name[i]; i++) {
		for (k = 0; k < n && name[i + k] && Creator_Lower((unsigned char)name[i + k]) == Creator_Key[k]; k++)
			;
		if (k == n) return name + i + n;
	}
	return NULL;
}

/* a flat file name: not empty, not '.' or '..', no separator, drive or stream */
static int Creator_Leaf_Ok(const char *leaf)
{
	if (!leaf || !leaf[0]) return 0;
	if (strcmp(leaf, ".") == 0 || strcmp(leaf, "..") == 0) return 0;
	return strpbrk(leaf, "\\/:") == NULL;
}

static int Creator_Map(const char *dir, const char *name, char *out, size_t size)
{
	const char *leaf = Creator_Leaf(name);
	int got;
	if (!leaf) return CREATOR_NOT;
	if (size) out[0] = 0;
	if (!dir || !dir[0] || !size || !Creator_Leaf_Ok(leaf)) return CREATOR_REFUSED;
	got = _snprintf(out, size, "%s\\%s", dir, leaf);
	if (got < 0 || (size_t)got >= size) {
		out[0] = 0;
		return CREATOR_REFUSED;
	}
	return CREATOR_MAPPED;
}

#endif
