# Closing: How to Reuse This

The architecture was the example. The method is the takeaway. The questions we asked at each level are portable; the next system you have never seen can start from them instead of from a blank page.

---

## 5.1 The Transferable Framework

Collect the *"question we ask"* moves from the climb. None of them mention code review. Each applies to whatever you build next.

1. **Why does this system exist?** Name the one scarcity it relieves, or do not build it.
2. **What mature system already solved a version of this?** Borrow its decomposition.
3. **What is the precise trigger, output, and the object on the arrows?** The contract matters more than the boxes.
4. **What does the mature version decompose into?** Find the hidden back half; stand on the highest rung you can afford.
5. **What does this reasoner need that is not in front of it?** Retrieve exactly that, and only that.
6. **What distinct kinds of state, by access pattern?** Kinds drive shapes; shapes drive stores.
7. **Can it prove how it got there, and what it cost?** Design the audit stream with the decision, not after.
8. **Where on the autonomy spectrum, and what signal moves a case along it?** Let the system earn trust case by case.
9. **What happens when each box fails?** Degrade to slower-but-correct, never fast-but-wrong.
10. **Count the data shapes before the databases.** One store until a shape proves it cannot live there — and prove the consolidation wins on the facts.
11. **Can the hard decision hide behind an interface?** Make the cheap choice now; swap one file later.

Notice that the most consequential architectural decision in this study — collapsing memory, truth, and time onto one Tiger Cloud spine — fell out of question 10, not out of a preference for any product. The store was derived, lane by lane, because the data shapes fit one Postgres-compatible database with the right extensions. That is the posture to carry: let the data shapes, the failure modes, and the proof requirement choose the architecture, and defend each choice on its merits.

> Design is not a parts list. It is a chain of questions, each one earning the next box. If a component cannot be traced back to a question you can defend, it is either missing a justification or it does not belong.

---

[← Part IV: The Implementation Plan](./04-the-implementation-plan.md) · [Index](./README.md)
