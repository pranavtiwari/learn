package streamproc

import (
	"errors"
	"fmt"
	"sort"
	"sync"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidInput   = errors.New("invalid input")
)

type WindowKind int

const (
	Tumbling WindowKind = iota
	Sliding
	Session
)

type Config struct {
	Kind            WindowKind
	Size            int64
	Slide           int64
	Gap             int64
	AllowedLateness int64
	OutOfOrderBound int64
}

type Event struct {
	Key       string
	Value     int64
	EventTime int64
	Partition int
}

type WindowResult struct {
	Key   string
	Start int64
	End   int64
	Sum   int64
	Count int64
	Late  bool
}

type windowState struct {
	key   string
	start int64
	end   int64
	sum   int64
	count int64
	fired bool
}

type Engine struct {
	mu        sync.Mutex
	cfg       Config
	windows   map[string]*windowState // fixed windows, keyed by key|start|end
	sessions  map[string][]*windowState
	partWM    map[int]int64
	partMax   map[int]int64
	watermark int64
	hasWM     bool
	queue     []WindowResult
	dead      []Event
}

func NewEngine(cfg Config) (*Engine, error) {
	if cfg.AllowedLateness < 0 || cfg.OutOfOrderBound < 0 {
		return nil, ErrInvalidInput
	}
	switch cfg.Kind {
	case Tumbling:
		if cfg.Size <= 0 {
			return nil, ErrInvalidInput
		}
	case Sliding:
		if cfg.Size <= 0 {
			return nil, ErrInvalidInput
		}
		if cfg.Slide == 0 {
			cfg.Slide = cfg.Size
		}
		if cfg.Slide <= 0 {
			return nil, ErrInvalidInput
		}
	case Session:
		if cfg.Gap <= 0 {
			return nil, ErrInvalidInput
		}
	default:
		return nil, ErrInvalidInput
	}
	return &Engine{
		cfg: cfg, windows: map[string]*windowState{}, sessions: map[string][]*windowState{},
		partWM: map[int]int64{}, partMax: map[int]int64{},
	}, nil
}

func fixedKey(key string, start, end int64) string {
	return fmt.Sprintf("%s\x00%d\x00%d", key, start, end)
}

func (e *Engine) recomputeWM() {
	if len(e.partWM) == 0 {
		return
	}
	var min int64
	first := true
	for _, v := range e.partWM {
		if first || v < min {
			min, first = v, false
		}
	}
	if !e.hasWM || min > e.watermark {
		e.watermark, e.hasWM = min, true
	}
}

func (e *Engine) allWindows() []*windowState {
	var out []*windowState
	for _, w := range e.windows {
		out = append(out, w)
	}
	for _, ws := range e.sessions {
		out = append(out, ws...)
	}
	return out
}

func sortWindows(ws []*windowState) {
	sort.Slice(ws, func(i, j int) bool {
		if ws[i].end != ws[j].end {
			return ws[i].end < ws[j].end
		}
		if ws[i].start != ws[j].start {
			return ws[i].start < ws[j].start
		}
		return ws[i].key < ws[j].key
	})
}

func resultOf(w *windowState, late bool) WindowResult {
	return WindowResult{Key: w.key, Start: w.start, End: w.end, Sum: w.sum, Count: w.count, Late: late}
}

func (e *Engine) sweep() {
	if !e.hasWM {
		return
	}
	ws := e.allWindows()
	sortWindows(ws)
	for _, w := range ws {
		if !w.fired && e.watermark >= w.end {
			w.fired = true
			e.queue = append(e.queue, resultOf(w, false))
		}
	}
	// cleanup retained windows past lateness
	if e.cfg.Kind == Session {
		for k, list := range e.sessions {
			keep := list[:0]
			// careful: reuse backing; build new slice instead
			keep = nil
			for _, w := range list {
				if !(w.fired && e.watermark >= w.end+e.cfg.AllowedLateness) {
					keep = append(keep, w)
				}
			}
			if len(keep) == 0 {
				delete(e.sessions, k)
			} else {
				e.sessions[k] = keep
			}
		}
	} else {
		for k, w := range e.windows {
			if w.fired && e.watermark >= w.end+e.cfg.AllowedLateness {
				delete(e.windows, k)
			}
		}
	}
}

func (e *Engine) Add(ev Event) error {
	if ev.EventTime < 0 || ev.Partition < 0 {
		return ErrInvalidInput
	}
	e.mu.Lock()
	defer e.mu.Unlock()
	// update partition watermark candidates
	if cur, ok := e.partMax[ev.Partition]; !ok || ev.EventTime > cur {
		e.partMax[ev.Partition] = ev.EventTime
	}
	cand := e.partMax[ev.Partition] - e.cfg.OutOfOrderBound
	if cur, ok := e.partWM[ev.Partition]; !ok || cand > cur {
		e.partWM[ev.Partition] = cand
	}
	e.recomputeWM()

	if e.cfg.Kind == Session {
		e.addSessionLocked(ev)
	} else {
		e.addFixedLocked(ev)
	}
	e.sweep()
	return nil
}

func (e *Engine) addFixedLocked(ev Event) {
	var starts []int64
	if e.cfg.Kind == Tumbling {
		starts = []int64{(ev.EventTime / e.cfg.Size) * e.cfg.Size}
	} else {
		// largest start <= t aligned to Slide, walking back while start >=0 and start+Size>t
		s := (ev.EventTime / e.cfg.Slide) * e.cfg.Slide
		for ; s >= 0 && s+e.cfg.Size > ev.EventTime; s -= e.cfg.Slide {
			starts = append(starts, s)
		}
	}
	anyAlive := false
	for _, start := range starts {
		end := start + e.cfg.Size
		k := fixedKey(ev.Key, start, end)
		w, exists := e.windows[k]
		isLateByWM := e.hasWM && e.watermark >= end
		isDead := e.hasWM && e.watermark >= end+e.cfg.AllowedLateness
		if isDead && !exists {
			continue
		}
		if exists && w.fired && isDead {
			// retained windows only exist while WM < end+lateness (sweep cleans
			// otherwise), but a watermark jump in this same Add may have
			// passed cleanup; treat as dead for this window.
			continue
		}
		anyAlive = true
		if !exists {
			w = &windowState{key: ev.Key, start: start, end: end}
			e.windows[k] = w
		}
		w.sum += ev.Value
		w.count++
		if w.fired {
			e.queue = append(e.queue, resultOf(w, true))
		} else if isLateByWM {
			// created/first touched after watermark passed, within lateness
			w.fired = true
			e.queue = append(e.queue, resultOf(w, true))
		}
	}
	if !anyAlive {
		e.dead = append(e.dead, ev)
	}
}

func (e *Engine) addSessionLocked(ev Event) {
	start, end := ev.EventTime, ev.EventTime+e.cfg.Gap
	list := e.sessions[ev.Key]
	var merged []*windowState
	var rest []*windowState
	mStart, mEnd := start, end
	sum, count := ev.Value, int64(1)
	anyFired := false
	for _, w := range list {
		if start <= w.end && w.start <= end { // overlap or touch
			merged = append(merged, w)
			if w.start < mStart {
				mStart = w.start
			}
			if w.end > mEnd {
				mEnd = w.end
			}
			sum += w.sum
			count += w.count
			anyFired = anyFired || w.fired
		} else {
			rest = append(rest, w)
		}
	}
	if len(merged) == 0 {
		if e.hasWM && e.watermark >= mEnd+e.cfg.AllowedLateness {
			e.dead = append(e.dead, ev)
			return
		}
		w := &windowState{key: ev.Key, start: mStart, end: mEnd, sum: sum, count: count}
		e.sessions[ev.Key] = append(rest, w)
		if e.hasWM && e.watermark >= mEnd {
			w.fired = true
			e.queue = append(e.queue, resultOf(w, true))
		}
		return
	}
	// merged with existing retained window(s)
	w := &windowState{key: ev.Key, start: mStart, end: mEnd, sum: sum, count: count, fired: anyFired}
	e.sessions[ev.Key] = append(rest, w)
	if anyFired {
		e.queue = append(e.queue, resultOf(w, true))
	} else if e.hasWM && e.watermark >= mEnd {
		w.fired = true
		e.queue = append(e.queue, resultOf(w, true))
	}
}

func (e *Engine) AdvanceWatermark(partition int, ts int64) error {
	if partition < 0 || ts < 0 {
		return ErrInvalidInput
	}
	e.mu.Lock()
	defer e.mu.Unlock()
	if cur, ok := e.partWM[partition]; !ok || ts > cur {
		e.partWM[partition] = ts
	}
	if _, ok := e.partMax[partition]; !ok {
		e.partMax[partition] = ts
	}
	e.recomputeWM()
	e.sweep()
	return nil
}

func (e *Engine) Watermark() (int64, bool) {
	e.mu.Lock()
	defer e.mu.Unlock()
	return e.watermark, e.hasWM
}

func (e *Engine) Drain() []WindowResult {
	e.mu.Lock()
	defer e.mu.Unlock()
	out := e.queue
	e.queue = nil
	if out == nil {
		out = []WindowResult{}
	}
	return out
}

func (e *Engine) DeadLetters() []Event {
	e.mu.Lock()
	defer e.mu.Unlock()
	out := append([]Event{}, e.dead...)
	return out
}

func (e *Engine) Flush() []WindowResult {
	e.mu.Lock()
	defer e.mu.Unlock()
	ws := e.allWindows()
	sortWindows(ws)
	var out []WindowResult
	for _, w := range ws {
		if !w.fired {
			w.fired = true
			out = append(out, resultOf(w, false))
		}
	}
	if out == nil {
		out = []WindowResult{}
	}
	return out
}
