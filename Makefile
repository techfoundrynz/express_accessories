PYTHON ?= python3
PKGS = lib_esp_led_strip lib_esp_led_strip_rs float_accessories

all: $(PKGS)

$(PKGS):
	$(MAKE) -C $@

test:
	$(PYTHON) float_accessories/conf/gen_conf.py
	$(MAKE) -C lib_esp_led_strip_rs defs
	$(MAKE) -C float_accessories lib/version-gen.lisp test

clean:
	for p in $(PKGS); do $(MAKE) -C $$p clean; done

.PHONY: all test clean $(PKGS)
