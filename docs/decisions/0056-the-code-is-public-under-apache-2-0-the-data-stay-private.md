# 0056. The code is public under Apache-2.0 in one repository; the data stay private

- Date: 2026-12-02
- Decided by: the project lead, in the Lead session (to-do rows B5 to B9 of the migration list); recorded by the Lead
- Status: accepted, amended by 0057 (point 1: the code is licensed under PolyForm Shield 1.0.0, not Apache-2.0)

## Context

The repository is to become public, together with the move of development to the ESI server. Two questions were open. The first was
which licence applies. The second was whether the framework parts should go to a separate public repository while the estimation code
stays private. The project lead asked how a later commercial product would be protected if others could take the code or patent the
method first.

The project lead's words in the Lead session on 2026-12-02, paraphrased in English:

- The licence can be Apache-2.0.
- Apart from the data, which are not published, all of the system's code is public in one public repository. A second repository is
  not needed.
- The question of who owns the software is set aside for now.

The ruling is kept in the Lead's state as `rulings/public_repository_apache_2026-12-02.md`.

## Decision

1. All of the system's code, the estimation engine included, is published under the Apache License 2.0. The text is the root `LICENSE`
   file, and `NOTICE` names the project and the third-party code still in the tree.
2. The data stay private: per-station estimates, truth and scores, the internal station list, the NDA data, and third-party files
   that carry no right to redistribute. They are untracked, kept in the private data root, and fall under the existing rule that the
   data stay confidential until ESI phase 4.
3. One repository stays in use. No separate framework repository is made.
4. The public repository starts from a fresh root commit of the cleaned tree. The old history, which holds per-station files, a
   revoked e-Stat application id and a personal author address, is never pushed or mirrored. The private repository is archived
   read-only.
5. The switch needs the conditions on the migration list (per-station and third-party files out, legacy code out, the host-specific
   code retired) and then the project lead's GO by hash.

## Mainstream equivalent

Apache-2.0 is the common permissive licence for infrastructure and data-platform code, for example Kubernetes, Apache Airflow and
MLflow. Unlike MIT, it carries an explicit patent grant and a patent-retaliation clause. Starting a public repository from a cleaned
tree is the usual answer when the history holds confidential material. Rewriting the history (`git filter-repo`) is the alternative.
It is not used here because every rewritten commit would still have to be audited, and forks or caches of the old commits would keep
the material.

## Consequences

- Anyone may use, change and sell the code, including in a competing product. What stays scarce is the data, the calibration and the
  operation of the platform.
- The licence grants users a licence to any patent the code embodies. Once the code is public, a patent on the method can only be
  defensive. Publication is also prior art against a third party's later patent on the same method.
- Dependencies must stay compatible. The dependency licence check (contract C45) lists every copyleft or unknown licence as a reviewed
  exception. It retires when GitHub's dependency review covers the public repository.
