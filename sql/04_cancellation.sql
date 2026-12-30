-- Apply in place. No table rewrite or changes to existing ledger entries.
CREATE OR REPLACE FUNCTION fn_cancel_contract(p_contract INT, p_expected INT[] DEFAULT NULL)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE pid INT; funded INT[]; mid INT;
BEGIN
  SELECT project_id INTO pid FROM contracts
    WHERE contract_id=p_contract AND status='active' FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Only active contracts can be cancelled.'; END IF;

  -- Payment operations lock a milestone first. Retry instead of waiting in reverse order.
  PERFORM 1 FROM milestones WHERE contract_id=p_contract ORDER BY milestone_id FOR UPDATE NOWAIT;
  SELECT ARRAY(SELECT milestone_id FROM milestones WHERE contract_id=p_contract
               AND status='funded' ORDER BY milestone_id) INTO funded;
  IF p_expected IS NOT NULL AND funded <> p_expected THEN
    RAISE EXCEPTION 'Funding changed. Review the milestones and confirm again.';
  END IF;
  FOREACH mid IN ARRAY funded LOOP
    PERFORM fn_refund_milestone(mid);
  END LOOP;

  -- The last refund may already have closed a contract without pending milestones.
  UPDATE contracts SET status='cancelled' WHERE contract_id=p_contract AND status='active';
  UPDATE projects SET status='cancelled' WHERE project_id=pid AND status='in_progress';
EXCEPTION WHEN lock_not_available THEN
  RAISE EXCEPTION 'A payment is in progress. Refresh and retry cancellation.';
END $$;

CREATE OR REPLACE FUNCTION fn_require_active_contract() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM 1 FROM contracts WHERE contract_id=NEW.contract_id AND status='active' FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Funding and release require an active contract.'; END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE TRIGGER trg_active_contract BEFORE UPDATE OF status ON milestones
  FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status AND NEW.status IN ('funded','released'))
  EXECUTE FUNCTION fn_require_active_contract();
