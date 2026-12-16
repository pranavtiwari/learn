package volcano

import "testing"

func TestOperatorsPipelineHashAndSortMergeJoin(t *testing.T) {
	users := []Row{
		{"user_id": 1, "dept": "eng", "country": "US"},
		{"user_id": 2, "dept": "eng", "country": "IN"},
		{"user_id": 3, "dept": "sales", "country": "IN"},
		{"user_id": 4, "dept": "ops", "country": "DE"},
	}
	orders := []Row{
		{"order_id": 10, "uid": 1, "amount": 50},
		{"order_id": 11, "uid": 1, "amount": 150},
		{"order_id": 12, "uid": 2, "amount": 300},
		{"order_id": 13, "uid": 3, "amount": 120},
		{"order_id": 14, "uid": 99, "amount": 500}, // unmatched
	}

	// Scan -> Filter(country == IN) -> HashJoin -> Aggregate(SUM, COUNT) -> TopK
	inUsers := NewFilter(NewSeqScan(users), func(r Row) bool {
		return r["country"] == "IN"
	})
	joined := NewHashJoin(inUsers, NewSeqScan(orders), "user_id", "uid")
	agg := NewAggregate(joined, []string{"dept"}, []AggSpec{
		{Func: AggSum, Col: "amount", As: "total"},
		{Func: AggCount, Col: "*", As: "cnt"},
		{Func: AggMax, Col: "amount", As: "max_amt"},
	})
	topk := NewTopK(agg, "total", true, 1)

	rows, err := Execute(topk)
	if err != nil {
		t.Fatalf("Execute failed: %v", err)
	}
	if len(rows) != 1 || rows[0]["dept"] != "eng" || rows[0]["total"] != 300.0 || rows[0]["cnt"] != 1 {
		t.Fatalf("unexpected pipeline result: %+v", rows)
	}

	// SortMergeJoin must handle duplicate keys on both sides (2 left x 2 right = 4 rows)
	leftDup := NewSeqScan([]Row{{"k": 5, "l": "a"}, {"k": 5, "l": "b"}, {"k": 1, "l": "c"}})
	rightDup := NewSeqScan([]Row{{"k": 5, "r": "x"}, {"k": 5, "r": "y"}, {"k": 9, "r": "z"}})
	smj := NewSortMergeJoin(leftDup, rightDup, "k", "k")
	dupRows, err := Execute(smj)
	if err != nil {
		t.Fatalf("SortMergeJoin failed: %v", err)
	}
	if len(dupRows) != 4 {
		t.Fatalf("expected 4 Cartesian match rows for duplicate join key 5, got %d (%+v)", len(dupRows), dupRows)
	}
}

func TestOptimizePredicatePushdownReducesJoinWork(t *testing.T) {
	users := []Row{
		{"id": 1, "tier": "pro"},
		{"id": 2, "tier": "free"},
		{"id": 3, "tier": "free"},
		{"id": 4, "tier": "free"},
	}
	orders := []Row{
		{"oid": 100, "uid": 1, "amt": 99},
		{"oid": 101, "uid": 2, "amt": 10},
		{"oid": 102, "uid": 3, "amt": 20},
	}

	plan := &PlanNode{
		Kind:         PlanFilter,
		RequiredCols: []string{"tier"},
		Predicate:    func(r Row) bool { return r["tier"] == "pro" },
		Left: &PlanNode{
			Kind: PlanProject,
			Cols: []string{"id", "tier", "oid", "amt"},
			Left: &PlanNode{
				Kind:     PlanJoin,
				LeftKey:  "id",
				RightKey: "uid",
				Left:     &PlanNode{Kind: PlanScan, Cols: []string{"id", "tier"}, Rows: users},
				Right:    &PlanNode{Kind: PlanScan, Cols: []string{"oid", "uid", "amt"}, Rows: orders},
			},
		},
	}

	opt := Optimize(plan)
	// After pushdown, root must be PlanProject wrapping PlanJoin whose Left is PlanFilter!
	if opt.Kind != PlanProject || opt.Left == nil || opt.Left.Kind != PlanJoin {
		t.Fatalf("expected Filter pushed past Project into Join, got %+v", opt)
	}
	if opt.Left.Left == nil || opt.Left.Left.Kind != PlanFilter {
		t.Fatalf("expected Filter pushed onto Join.Left, got %+v", opt.Left.Left)
	}

	op, err := Compile(opt)
	if err != nil {
		t.Fatalf("Compile failed: %v", err)
	}
	res, err := Execute(op)
	if err != nil {
		t.Fatalf("Execute failed: %v", err)
	}
	if len(res) != 1 || res[0]["oid"] != 100 {
		t.Fatalf("expected 1 row (oid=100), got %+v", res)
	}
}

func TestSharedColumnFilterNotPushedLeftAndScanHook(t *testing.T) {
	left := []Row{
		{"id": 1, "status": "drop", "lcol": "a"},
		{"id": 2, "status": "keep", "lcol": "b"},
	}
	right := []Row{
		{"uid": 1, "status": "keep", "rcol": 10},
		{"uid": 2, "status": "drop", "rcol": 20},
	}

	// Filter requires "status", which exists in BOTH Left and Right (Right wins on mergeRows).
	// Optimize MUST NOT push it onto Join.Left!
	sharedPlan := &PlanNode{
		Kind:         PlanFilter,
		RequiredCols: []string{"status"},
		Predicate:    func(r Row) bool { return r["status"] == "keep" },
		Left: &PlanNode{
			Kind:     PlanJoin,
			LeftKey:  "id",
			RightKey: "uid",
			Left:     &PlanNode{Kind: PlanScan, Cols: []string{"id", "status", "lcol"}, Rows: left},
			Right:    &PlanNode{Kind: PlanScan, Cols: []string{"uid", "status", "rcol"}, Rows: right},
		},
	}
	optShared := Optimize(sharedPlan)
	joinNode := optShared
	if optShared.Kind == PlanFilter {
		joinNode = optShared.Left
	}
	if joinNode == nil || joinNode.Kind != PlanJoin || joinNode.Left.Kind != PlanScan {
		t.Fatalf("shared-column filter must NOT be pushed onto Join.Left: %+v", optShared)
	}
	op, err := Compile(optShared)
	if err != nil {
		t.Fatal(err)
	}
	rows, err := Execute(op)
	if err != nil {
		t.Fatal(err)
	}
	// Right-wins: id=1 joins with uid=1 (right.status == "keep"), id=2 joins with uid=2 (right.status == "drop")
	if len(rows) != 1 || rows[0]["id"] != 1 || rows[0]["rcol"] != 10 {
		t.Fatalf("expected row id=1 (right-wins status=keep), got %+v", rows)
	}

	// ScanHook + predicate pushdown reduces rows entering Join
	leftScanned := 0
	var predChecksBefore, predChecksAfter int
	manyLeft := []Row{
		{"id": 1, "tier": "pro"},
		{"id": 2, "tier": "free"},
		{"id": 3, "tier": "free"},
		{"id": 4, "tier": "free"},
	}
	manyRight := []Row{
		{"uid": 1, "amt": 10}, {"uid": 2, "amt": 20}, {"uid": 2, "amt": 30},
		{"uid": 3, "amt": 40}, {"uid": 4, "amt": 50}, {"uid": 4, "amt": 60},
	}
	unoptPlan := &PlanNode{
		Kind:         PlanFilter,
		RequiredCols: []string{"tier"},
		Predicate: func(r Row) bool {
			predChecksBefore++
			return r["tier"] == "pro"
		},
		Left: &PlanNode{
			Kind:     PlanJoin,
			LeftKey:  "id",
			RightKey: "uid",
			Left: &PlanNode{
				Kind:     PlanScan,
				Cols:     []string{"id", "tier"},
				Rows:     manyLeft,
				ScanHook: func(Row) { leftScanned++ },
			},
			Right: &PlanNode{Kind: PlanScan, Cols: []string{"uid", "amt"}, Rows: manyRight},
		},
	}
	unoptOp, err := Compile(unoptPlan)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Execute(unoptOp); err != nil {
		t.Fatal(err)
	}
	if leftScanned != len(manyLeft) {
		t.Fatalf("expected ScanHook called %d times, got %d", len(manyLeft), leftScanned)
	}

	optPlan := Optimize(&PlanNode{
		Kind:         PlanFilter,
		RequiredCols: []string{"tier"},
		Predicate: func(r Row) bool {
			predChecksAfter++
			return r["tier"] == "pro"
		},
		Left: unoptPlan.Left,
	})
	optOp, err := Compile(optPlan)
	if err != nil {
		t.Fatal(err)
	}
	optRes, err := Execute(optOp)
	if err != nil {
		t.Fatal(err)
	}
	if len(optRes) != 1 || predChecksAfter >= predChecksBefore {
		t.Fatalf("expected pushed-down filter to check fewer rows (%d < %d), res=%+v", predChecksAfter, predChecksBefore, optRes)
	}
}

func TestAggregatesProjectTopKEdgesAndNilJoinKeys(t *testing.T) {
	rows := []Row{
		{"g1": "a|b", "g2": "c", "val": 10, "tag": "x"},
		{"g1": "a|b", "g2": "c", "val": "bad", "tag": "y"}, // non-numeric ignored by AggAvg denominator
		{"g1": "a", "g2": "b|c", "val": 30, "tag": "z"},    // must NOT collide with ("a|b", "c")
	}

	proj := NewProject(NewSeqScan(rows), []string{"g1", "g2", "val"})
	projRows, err := Execute(proj)
	if err != nil {
		t.Fatal(err)
	}
	if _, hasTag := projRows[0]["tag"]; hasTag || len(projRows[0]) != 3 {
		t.Fatalf("Project leaked unprojected column: %+v", projRows[0])
	}

	agg := NewAggregate(NewSeqScan(rows), []string{"g1", "g2"}, []AggSpec{
		{Func: AggAvg, Col: "val", As: "avg_val"},
		{Func: AggMin, Col: "val", As: "min_val"},
		{Func: AggCount, Col: "val", As: "cnt_val"},
	})
	aggRows, err := Execute(agg)
	if err != nil {
		t.Fatal(err)
	}
	if len(aggRows) != 2 {
		t.Fatalf("expected 2 distinct groups (no delimiter collision), got %d (%+v)", len(aggRows), aggRows)
	}
	if aggRows[0]["avg_val"] != 10.0 || aggRows[0]["min_val"] != 10 || aggRows[0]["cnt_val"] != 2 {
		t.Fatalf("unexpected group 0 aggregates: %+v", aggRows[0])
	}
	if aggRows[1]["avg_val"] != 30.0 || aggRows[1]["min_val"] != 30 {
		t.Fatalf("unexpected group 1 aggregates: %+v", aggRows[1])
	}

	// TopK ascending and k <= 0
	topInput := []Row{{"v": 30}, {"v": 10}, {"v": 20}, {"v": nil}, {"v": "str"}}
	asc, err := Execute(NewTopK(NewSeqScan(topInput), "v", false, 3))
	if err != nil {
		t.Fatal(err)
	}
	if len(asc) != 3 || asc[0]["v"] != nil || asc[1]["v"] != 10 || asc[2]["v"] != 20 {
		t.Fatalf("unexpected ascending TopK order (nil < numeric < string): %+v", asc)
	}
	for _, k := range []int{0, -1} {
		empty, err := Execute(NewTopK(NewSeqScan(topInput), "v", false, k))
		if err != nil || len(empty) != 0 {
			t.Fatalf("TopK(k=%d) = %+v, %v; want 0 rows", k, empty, err)
		}
	}

	// HashJoin and SortMergeJoin must align numeric types (int vs float64) and skip nil join keys
	left := []Row{{"k": nil, "l": 1}, {"k": 5, "l": 2}, {"k": "<nil>", "l": 3}}
	right := []Row{{"k": nil, "r": 10}, {"k": float64(5), "r": 20}}
	hjRows, err := Execute(NewHashJoin(NewSeqScan(left), NewSeqScan(right), "k", "k"))
	if err != nil {
		t.Fatal(err)
	}
	smjRows, err := Execute(NewSortMergeJoin(NewSeqScan(left), NewSeqScan(right), "k", "k"))
	if err != nil {
		t.Fatal(err)
	}
	if len(hjRows) != 1 || hjRows[0]["l"] != 2 || hjRows[0]["r"] != 20 {
		t.Fatalf("HashJoin numeric/nil mismatch: %+v", hjRows)
	}
	if len(smjRows) != 1 || smjRows[0]["l"] != 2 || smjRows[0]["r"] != 20 {
		t.Fatalf("SortMergeJoin numeric/nil mismatch: %+v", smjRows)
	}
}
