// Earth & Beyond client (reconstruction)
/*
** d3d8shot_ui.c: the UI layout query (test-plan C7), included at the end of d3d8shot.c (one translation unit).
**
** A trigger file (D3D8SHOT_TRIGGER) whose first line starts 'gadgets ' asks for the gadgets the client's input
** reaches now, and where on the screen each one takes a click:
**
**   gadgets ID KERNEL LOGINVT CLIENTVT PROBE [STEP]
**
** KERNEL is the address of KernelClass::Instance (client.exe 0xBDADBC; our build's from its client.map),
** LOGINVT / CLIENTVT the tables of LoginTaskClass / ClientTaskClass (0xB040D4 / 0xB03FF4 in client.exe), all hex.
** PROBE is 'all', 'none', 'at:X,Y' (the gadget a click at that point goes to, probed; answered in an 'at X Y INDEX'
** line, INDEX -1 for none) or gadget addresses (hex, comma-separated) from an earlier answer; STEP the grid in
** client pixels (default 4). The answer is <D3D8SHOT_DIR>\gadgets_ID.txt (written as .tmp and renamed), tab-separated:
**
**   window  W H  frame F  cursor X Y  ms T
**   root    kernel K  task P VT  source login|client|none  manager M
**   gadget  INDEX LIST PTR VT ID BITS2C IFACE IFACEVT ROBJVT ROBJNAME TIPNAME TIPTEXT LABEL  FRONT  HIT
**
** FRONT is 'n x0 y0 x1 y1 cx cy' over the grid points where this gadget is the first one in the manager's order whose
** Is_Over answers (the one a click there goes to: GadgetClass::Process_Input 0x65F780), cx cy the front point
** nearest the middle of that box; HIT the same box over every point where Is_Over answers ('-' when not probed).
**
** Where the client keeps it (the project's reconstruction, the same offsets in client.exe and our build):
**   KernelClass::Instance -> +0x04 Current_Task (the focused task: Get_Focus_Task 0x443BF0)
**   LoginTaskClass +0x10 its CharacterView (the FAIL_IF '!CharacterView' in 0x767DA0) -> +0x2C GadgetListManager
**   ClientTaskClass +0x78 SpaceClientClass -> +0x1278 GadgetListManager (the current view's; Do_Frame 0x742B60)
**   GadgetListManager +0x00 GroupLists, a std::list of std::list<GadgetClass *> * (VC6: allocator, head, size;
**     a node is next, prev, value), walked as GadgetListIteratorClass does (0x661D20-0x661E80)
**   GadgetClass: +0x04 Id, +0x08 its window (InterfaceMemberClass), +0x14 tooltip text, +0x24 tooltip name
**     ('%s_%s', Set_Tooltip_Name 0x65F340), +0x2C bits (bit 5 enabled); slot +0x08 As_RObjGadget,
**     +0x30 Is_Over(x, y) in 0..1 of the client area (w32mouse.cpp: x / (width - 1))
**   RenderObjGadgetClass +0x30 its RenderObjClass, whose slot +0x10 is Get_Name (the W3D 'CONTAINER.MESH' name);
**     a model named 'FontSys' (fontsys.cpp's Get_Name 0x67EF20) is a line of text: LABEL its Info.Text, +0xFC
**     (0x6D87D0), the drop-down rows' words ('-' for any other model)
** Is_Over is called from here, inside Present, on the client's own thread: some overrides keep hover state
** (sliders, proxies, the skills dots), so every gadget is asked once more at the virtual cursor afterwards, as the
** client's next frame would. Every pointer is checked with VirtualQuery before it is read (no exception: the crash
** log's vectored handler would log one).
*/

#define UI_MAX_GADGETS	2048

typedef unsigned char (__fastcall *Ui_IsOverType)(void *self, int edx, float x, float y);
typedef void *(__fastcall *Ui_GetType)(void *self, int edx);

typedef struct {
	DWORD Ptr, Vt, List;
	int Probe;
	int FrontN, FX0, FY0, FX1, FY1, CX, CY;
	int HitN, HX0, HY0, HX1, HY1;
} Ui_Gadget;

static Ui_Gadget *Ui_List = NULL;
static DWORD Ui_ImageLo = 0, Ui_ImageHi = 0;

static int Ui_Readable(DWORD p, DWORD n)
{
	MEMORY_BASIC_INFORMATION m;
	DWORD end = p + n;
	if (p < 0x10000 || end < p) return 0;
	while (p < end) {
		if (!VirtualQuery((void *)p, &m, sizeof(m))) return 0;
		if (m.State != MEM_COMMIT || (m.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return 0;
		if (!(m.Protect & (PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE
				| PAGE_EXECUTE_WRITECOPY))) return 0;
		p = (DWORD)m.BaseAddress + m.RegionSize;
	}
	return 1;
}

static DWORD Ui_U32(DWORD p)
{
	return Ui_Readable(p, 4) ? *(DWORD *)p : 0;
}

/* an object whose table lies in the exe and whose slot is code of the exe: the slot's function, else 0 */
static DWORD Ui_Slot(DWORD obj, int offset)
{
	DWORD vt = Ui_U32(obj), fn;
	if (vt < Ui_ImageLo || vt >= Ui_ImageHi) return 0;
	fn = Ui_U32(vt + offset);
	return (fn >= Exe_Lo && fn < Exe_Hi) ? fn : 0;
}

static void Ui_String(DWORD p, char *out, int size)
{
	int i = 0;
	if (p) {
		for (; i < size - 1 && Ui_Readable(p + i, 1); i++) {
			char c = *(char *)(p + i);
			if (!c) break;
			out[i] = (c == '\t' || c == '\r' || c == '\n' || (unsigned char)c < 0x20) ? ' ' : c;
		}
	}
	out[i] = 0;
	if (!i) strcpy(out, "-");
}

static HWND Ui_Window;
static BOOL CALLBACK Ui_Find_Window(HWND w, LPARAM best)
{
	DWORD pid = 0;
	RECT r;
	GetWindowThreadProcessId(w, &pid);
	if (pid == GetCurrentProcessId() && IsWindowVisible(w) && GetClientRect(w, &r)) {
		LONG area = (r.right - r.left) * (r.bottom - r.top);
		if (area > *(LONG *)best) {
			*(LONG *)best = area;
			Ui_Window = w;
		}
	}
	return TRUE;
}

static int Ui_Over(DWORD gadget, DWORD fn, float x, float y)
{
	int r = 0;
	__try {
		r = ((Ui_IsOverType)fn)((void *)gadget, 0, x, y) & 0xFF;
	} __except (EXCEPTION_EXECUTE_HANDLER) {
		r = 0;
	}
	return r != 0;
}

/* the manager the focused task's input goes to (0: none), and which kind of task it came from */
static DWORD Ui_Manager(DWORD kernel, DWORD loginvt, DWORD clientvt, DWORD *task, const char **source)
{
	DWORD inst = Ui_U32(kernel), vt, view, client;
	*task = 0;
	*source = "none";
	if (!inst) return 0;
	*task = Ui_U32(inst + 0x04);
	if (!*task) return 0;
	vt = Ui_U32(*task);
	if (vt == loginvt) {
		*source = "login";
		view = Ui_U32(*task + 0x10);
		return view ? Ui_U32(view + 0x2C) : 0;
	}
	if (vt == clientvt) {
		*source = "client";
		client = Ui_U32(*task + 0x78);
		return client ? Ui_U32(client + 0x1278) : 0;
	}
	return 0;
}

static int Ui_Collect(DWORD manager)
{
	DWORD head = Ui_U32(manager + 0x04), node, inner, ihead, gnode;
	int n = 0, lists = 0, guard = 0;
	if (!head) return 0;
	for (node = Ui_U32(head); node && node != head && guard < 4096; node = Ui_U32(node), guard++) {
		inner = Ui_U32(node + 0x08);
		ihead = inner ? Ui_U32(inner + 0x04) : 0;
		if (ihead) {
			int g2 = 0;
			for (gnode = Ui_U32(ihead); gnode && gnode != ihead && g2 < UI_MAX_GADGETS; gnode = Ui_U32(gnode), g2++) {
				DWORD g = Ui_U32(gnode + 0x08);
				if (g && n < UI_MAX_GADGETS && Ui_Readable(g, 0x30)) {
					memset(&Ui_List[n], 0, sizeof(Ui_List[n]));
					Ui_List[n].Ptr = g;
					Ui_List[n].Vt = Ui_U32(g);
					Ui_List[n].List = lists;
					Ui_List[n].FX0 = Ui_List[n].FY0 = Ui_List[n].HX0 = Ui_List[n].HY0 = 0x7FFFFFFF;
					Ui_List[n].FX1 = Ui_List[n].FY1 = Ui_List[n].HX1 = Ui_List[n].HY1 = -1;
					n++;
				}
			}
		}
		lists++;
	}
	return n;
}

static void Ui_Box(int *n, int *x0, int *y0, int *x1, int *y1, int x, int y)
{
	(*n)++;
	if (x < *x0) *x0 = x;
	if (y < *y0) *y0 = y;
	if (x > *x1) *x1 = x;
	if (y > *y1) *y1 = y;
}

/* the first gadget (index) whose Is_Over answers at x, y, looking no further than 'upto' (-1: none) */
static int Ui_Front(int count, int upto, DWORD *fns, float fx, float fy)
{
	int i;
	for (i = 0; i < count && i <= upto; i++) {
		if (fns[i] && Ui_Over(Ui_List[i].Ptr, fns[i], fx, fy)) return i;
	}
	return -1;
}

static void Ui_Request(void)
{
	char line[1024], out[MAX_PATH], tmp[MAX_PATH], id[64], probe[900], name[128], tip[128], text[96], label[96];
	DWORD kernel = 0, loginvt = 0, clientvt = 0, task, manager, fns[UI_MAX_GADGETS];
	const char *source;
	int step = 4, count, i, x, y, w, h, any = 0, atx = -1, aty = -1, atfront = -1;
	LONG best = 0;
	RECT r;
	DWORD t0 = GetTickCount();
	FILE *f;
	line[0] = 0;
	f = fopen(Trigger, "r");
	if (f) {
		if (!fgets(line, sizeof(line), f)) line[0] = 0;
		fclose(f);
	}
	DeleteFileA(Trigger);
	probe[0] = 0;
	if (sscanf(line, "gadgets %63s %lx %lx %lx %899s %d", id, &kernel, &loginvt, &clientvt, probe, &step) < 5) {
		Log("frame %d: gadgets: bad request '%s'\n", Presented, line);
		return;
	}
	kernel = Rebase_Exe(kernel);
	loginvt = Rebase_Exe(loginvt);
	clientvt = Rebase_Exe(clientvt);
	for (i = 0; id[i]; i++) {
		char c = id[i];
		if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) id[i] = '_';
	}
	if (step < 1) step = 1;
	if (!Ui_ImageLo) {
		BYTE *base = (BYTE *)GetModuleHandleA(NULL);
		IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
		Ui_ImageLo = (DWORD)base;
		Ui_ImageHi = Ui_ImageLo + nt->OptionalHeader.SizeOfImage;
	}
	if (!Ui_List) Ui_List = (Ui_Gadget *)malloc(sizeof(Ui_Gadget) * UI_MAX_GADGETS);
	Ui_Window = NULL;
	EnumWindows(Ui_Find_Window, (LPARAM)&best);
	w = 0, h = 0;
	if (Ui_Window && GetClientRect(Ui_Window, &r)) {
		w = r.right - r.left;
		h = r.bottom - r.top;
	}
	manager = Ui_Manager(kernel, loginvt, clientvt, &task, &source);
	count = (manager && Ui_List) ? Ui_Collect(manager) : 0;
	for (i = 0; i < count; i++) {
		fns[i] = Ui_Slot(Ui_List[i].Ptr, 0x30);
		if (!strcmp(probe, "all")) {
			Ui_List[i].Probe = 1;
		} else if (strcmp(probe, "none")) {
			char hex[16];
			sprintf(hex, "%lx", Ui_List[i].Ptr);
			{
				const char *p = probe;
				size_t len = strlen(hex);
				while ((p = strstr(p, hex)) != NULL) {
					if ((p == probe || p[-1] == ',') && (p[len] == 0 || p[len] == ',')) { Ui_List[i].Probe = 1; break; }
					p += len;
				}
			}
		}
		any |= Ui_List[i].Probe;
	}
	if (sscanf(probe, "at:%d,%d", &atx, &aty) == 2 && w > 1 && h > 1) {
		/* the gadget a click at this one point goes to, probed */
		atfront = Ui_Front(count, count - 1, fns, (float)atx / (float)(w - 1), (float)aty / (float)(h - 1));
		if (atfront >= 0) {
			Ui_List[atfront].Probe = 1;
			any = 1;
		}
	}
	if (any && w > 1 && h > 1) {
		/* the grid: each point to the client's 0..1 as w32mouse.cpp makes it */
		for (y = step / 2; y < h; y += step) {
			float fy = (float)y / (float)(h - 1);
			for (x = step / 2; x < w; x += step) {
				float fx = (float)x / (float)(w - 1);
				if (!strcmp(probe, "all")) {
					int front = -1;
					for (i = 0; i < count; i++) {
						if (!fns[i] || !Ui_Over(Ui_List[i].Ptr, fns[i], fx, fy)) continue;
						Ui_Box(&Ui_List[i].HitN, &Ui_List[i].HX0, &Ui_List[i].HY0, &Ui_List[i].HX1, &Ui_List[i].HY1, x, y);
						if (front < 0) {
							front = i;
							Ui_Box(&Ui_List[i].FrontN, &Ui_List[i].FX0, &Ui_List[i].FY0, &Ui_List[i].FX1, &Ui_List[i].FY1, x, y);
						}
					}
				} else {
					for (i = 0; i < count; i++) {
						if (!Ui_List[i].Probe || !fns[i] || !Ui_Over(Ui_List[i].Ptr, fns[i], fx, fy)) continue;
						Ui_Box(&Ui_List[i].HitN, &Ui_List[i].HX0, &Ui_List[i].HY0, &Ui_List[i].HX1, &Ui_List[i].HY1, x, y);
						if (Ui_Front(count, i - 1, fns, fx, fy) < 0) {
							Ui_Box(&Ui_List[i].FrontN, &Ui_List[i].FX0, &Ui_List[i].FY0, &Ui_List[i].FX1, &Ui_List[i].FY1, x, y);
						}
					}
				}
			}
		}
		/* each probed gadget's click point: the front point nearest the middle of its front box */
		for (i = 0; i < count; i++) {
			Ui_Gadget *g = &Ui_List[i];
			int mx, my, bestd = 0x7FFFFFFF;
			if (!g->Probe || !g->FrontN) continue;
			mx = (g->FX0 + g->FX1) / 2;
			my = (g->FY0 + g->FY1) / 2;
			g->CX = g->FX0;
			g->CY = g->FY0;
			for (y = g->FY0; y <= g->FY1; y += step) {
				for (x = g->FX0; x <= g->FX1; x += step) {
					int d = (x - mx) * (x - mx) + (y - my) * (y - my);
					float fx = (float)x / (float)(w - 1), fy = (float)y / (float)(h - 1);
					if (d >= bestd || !fns[i] || !Ui_Over(g->Ptr, fns[i], fx, fy)) continue;
					if (Ui_Front(count, i - 1, fns, fx, fy) >= 0) continue;
					bestd = d;
					g->CX = x;
					g->CY = y;
				}
			}
		}
		/* the hover state back to the virtual cursor's, as the client's next frame would leave it */
		if (In_Window && w > 1 && h > 1) {
			float cx = (float)In_Cursor.x / (float)(w - 1), cy = (float)In_Cursor.y / (float)(h - 1);
			if (cx < 0.0f) cx = 0.0f;
			if (cx > 1.0f) cx = 1.0f;
			if (cy < 0.0f) cy = 0.0f;
			if (cy > 1.0f) cy = 1.0f;
			for (i = 0; i < count; i++) {
				if (fns[i]) Ui_Over(Ui_List[i].Ptr, fns[i], cx, cy);
			}
		}
	}
	sprintf(out, "%s\\gadgets_%s.txt", Dir, id);
	sprintf(tmp, "%s.tmp", out);
	f = fopen(tmp, "w");
	if (!f) {
		Log("frame %d: gadgets %s: cannot write %s\n", Presented, id, tmp);
		return;
	}
	fprintf(f, "window\t%d\t%d\tframe\t%d\tcursor\t%ld\t%ld\tms\t%lu\n", w, h, Presented, In_Cursor.x, In_Cursor.y,
		GetTickCount() - t0);
	fprintf(f, "root\tkernel\t%08lX\ttask\t%08lX\t%08lX\tsource\t%s\tmanager\t%08lX\n", Ui_U32(kernel), task,
		Ui_U32(task), source, manager);
	if (atx >= 0) fprintf(f, "at\t%d\t%d\t%d\n", atx, aty, atfront);
	for (i = 0; i < count; i++) {
		Ui_Gadget *g = &Ui_List[i];
		DWORD iface = Ui_U32(g->Ptr + 0x08), robj = 0, as = Ui_Slot(g->Ptr, 0x08), getname;
		name[0] = 0;
		if (as) {
			DWORD self = 0;
			__try {
				self = (DWORD)((Ui_GetType)as)((void *)g->Ptr, 0);
			} __except (EXCEPTION_EXECUTE_HANDLER) {
				self = 0;
			}
			if (self) robj = Ui_U32(self + 0x30);
		}
		if (robj && (getname = Ui_Slot(robj, 0x10)) != 0) {
			DWORD s = 0;
			__try {
				s = (DWORD)((Ui_GetType)getname)((void *)robj, 0);
			} __except (EXCEPTION_EXECUTE_HANDLER) {
				s = 0;
			}
			Ui_String(s, name, sizeof(name));
		} else {
			strcpy(name, "-");
		}
		if (robj && !strcmp(name, "FontSys")) Ui_String(Ui_U32(robj + 0xFC), label, sizeof(label));
		else strcpy(label, "-");
		Ui_String(Ui_U32(g->Ptr + 0x24), tip, sizeof(tip));
		Ui_String(Ui_U32(g->Ptr + 0x14), text, sizeof(text));
		fprintf(f, "gadget\t%d\t%lu\t%08lX\t%08lX\t%ld\t%08lX\t%08lX\t%08lX\t%08lX\t%s\t%s\t%s\t%s", i, g->List, g->Ptr,
			g->Vt, (long)Ui_U32(g->Ptr + 0x04), Ui_U32(g->Ptr + 0x2C), iface, Ui_U32(iface), robj ? Ui_U32(robj) : 0, name, tip,
			text, label);
		if (g->Probe) {
			if (g->FrontN) fprintf(f, "\t%d %d %d %d %d %d %d", g->FrontN, g->FX0, g->FY0, g->FX1, g->FY1, g->CX, g->CY);
			else fprintf(f, "\t0");
			if (g->HitN) fprintf(f, "\t%d %d %d %d %d\n", g->HitN, g->HX0, g->HY0, g->HX1, g->HY1);
			else fprintf(f, "\t0\n");
		} else {
			fprintf(f, "\t-\t-\n");
		}
	}
	fclose(f);
	MoveFileExA(tmp, out, MOVEFILE_REPLACE_EXISTING);
	Log("frame %d: gadgets %s: %s manager %08lX, %d gadgets, probe %s step %d, %lu ms\n", Presented, id, source, manager,
		count, any ? probe : "none", step, GetTickCount() - t0);
}
