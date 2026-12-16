package streamproc

import (
	"errors"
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
	_ = cfg
	return nil, ErrNotImplemented
}

func (e *Engine) Add(ev Event) error {
	_ = e
	_ = ev
	return ErrNotImplemented
}

func (e *Engine) AdvanceWatermark(partition int, ts int64) error {
	_ = partition
	_ = ts
	return ErrNotImplemented
}

func (e *Engine) Watermark() (int64, bool) {
	return 0, false
}

func (e *Engine) Drain() []WindowResult {
	return []WindowResult{}
}

func (e *Engine) DeadLetters() []Event {
	return []Event{}
}

func (e *Engine) Flush() []WindowResult {
	return []WindowResult{}
}
