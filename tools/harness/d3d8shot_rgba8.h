/*
** The draw log's "rgba8" texture hash (client contract section 13.3): FNV-1a 64 of level 0 converted to RGBA8, rows
** top-down, pitch padding left out, one byte each of R, G, B, A per texel. Narrow channels are widened by bit
** replication; a format without alpha reads 255, one without colour (A8) reads 0, luminance reads L in R, G and B.
** Palette formats (P8, A8P8) are not converted: the palette is not read, so they have no rgba8 hash.
** tools/harness/semdraw.py:rgba8_texel is the same rule; test_semdraw.py compiles this header and compares them.
*/

/* bytes of a source texel, 0: a format that is not converted (block-compressed, palette, unknown) */
static unsigned Rgba8_Bpp(unsigned long format)
{
	switch (format) {
	case 21: case 22: return 4;											/* A8R8G8B8, X8R8G8B8 */
	case 20: return 3;													/* R8G8B8 */
	case 23: case 24: case 25: case 26: case 29: case 30: case 51: return 2;
	case 27: case 28: case 50: case 52: return 1;
	}
	return 0;
}

static unsigned char Rgba8_5(unsigned v) { return (unsigned char)((v << 3) | (v >> 2)); }
static unsigned char Rgba8_6(unsigned v) { return (unsigned char)((v << 2) | (v >> 4)); }
static unsigned char Rgba8_4(unsigned v) { return (unsigned char)(v * 17); }
static unsigned char Rgba8_3(unsigned v) { return (unsigned char)((v << 5) | (v << 2) | (v >> 1)); }

/* one texel (its Rgba8_Bpp bytes at p) as R, G, B, A */
static void Rgba8_Texel(unsigned long format, const unsigned char *p, unsigned char *o)
{
	unsigned v = p[0];
	if (Rgba8_Bpp(format) == 2) v |= (unsigned)p[1] << 8;
	o[0] = o[1] = o[2] = 0;
	o[3] = 255;
	switch (format) {
	case 21: o[3] = p[3];			/* fall through: B, G, R in memory */
	case 22: case 20: o[0] = p[2]; o[1] = p[1]; o[2] = p[0]; break;
	case 23: o[0] = Rgba8_5(v >> 11); o[1] = Rgba8_6((v >> 5) & 63); o[2] = Rgba8_5(v & 31); break;
	case 25: o[3] = (unsigned char)((v >> 15) * 255);		/* fall through */
	case 24: o[0] = Rgba8_5((v >> 10) & 31); o[1] = Rgba8_5((v >> 5) & 31); o[2] = Rgba8_5(v & 31); break;
	case 26: o[3] = Rgba8_4(v >> 12);						/* fall through */
	case 30: o[0] = Rgba8_4((v >> 8) & 15); o[1] = Rgba8_4((v >> 4) & 15); o[2] = Rgba8_4(v & 15); break;
	case 29: o[3] = (unsigned char)(v >> 8);				/* fall through */
	case 27: o[0] = Rgba8_3((v >> 5) & 7); o[1] = Rgba8_3((v >> 2) & 7); o[2] = (unsigned char)((v & 3) * 85); break;
	case 28: o[3] = (unsigned char)v; break;
	case 50: o[0] = o[1] = o[2] = (unsigned char)v; break;
	case 51: o[0] = o[1] = o[2] = (unsigned char)v; o[3] = (unsigned char)(v >> 8); break;
	case 52: o[0] = o[1] = o[2] = Rgba8_4(v & 15); o[3] = Rgba8_4(v >> 4); break;
	}
}

/* h carried over one row of width texels */
static unsigned __int64 Rgba8_Fnv(unsigned __int64 h, unsigned long format, const unsigned char *row, unsigned width)
{
	unsigned x, i, bpp = Rgba8_Bpp(format);
	unsigned char o[4];
	for (x = 0; x < width; x++) {
		Rgba8_Texel(format, row + x * bpp, o);
		for (i = 0; i < 4; i++) {
			h ^= o[i];
			h *= 0x100000001b3ui64;
		}
	}
	return h;
}
