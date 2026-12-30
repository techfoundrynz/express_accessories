PYTHON ?= python3
LBM_TEST_RUNNER ?= /tmp/fa_lbm_runner
PKGS = lib_esp_led_strip lib_esp_led_strip_rs float_accessories

all: $(PKGS)

$(PKGS):
	$(MAKE) -C $@

test:
	$(PYTHON) float_accessories/conf/gen_conf.py
	$(MAKE) -C lib_esp_led_strip_rs defs
	$(MAKE) -C float_accessories lib/version-gen.lisp test LBM_TEST_RUNNER="$(LBM_TEST_RUNNER)"
	for t in $(sort $(dir $(wildcard lib_*/tests/test_*.py))); do \
		LBM_TEST_RUNNER="$(LBM_TEST_RUNNER)" $(PYTHON) -m unittest discover -s $$t -v || exit 1; \
	done

clean:
	for p in $(PKGS); do $(MAKE) -C $$p clean; done

.PHONY: all test clean $(PKGS)
