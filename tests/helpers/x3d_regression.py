"""What more than one test module takes from ``tests/unit/x3d/test_x3d_regression.py``."""


def stepped_clock_document(when, step):
    """A box whose emissive red is 0 until `when` less half a `step`, 1 from
    `when` and half a `step`, and half way between at `when`: a looping
    TimeSensor of one second, started at 0, read at world time `when`"""
    fraction = when % 1.0
    keys = '0 %r %r 1' % (fraction - step / 2, fraction + step / 2)
    return '''
      <TimeSensor DEF="Clock" startTime="0" cycleInterval="1" loop="true"/>
      <ColorInterpolator DEF="Paint" key="%s" keyValue="0 0 0 0 0 0 1 0 0 1 0 0"/>
      <Shape><Appearance><Material DEF="Skin" diffuseColor="0 0 0" emissiveColor="0 0 0"/>
        </Appearance><Box/></Shape>
      <ROUTE fromNode="Clock" fromField="fraction_changed" toNode="Paint" toField="set_fraction"/>
      <ROUTE fromNode="Paint" fromField="value_changed" toNode="Skin" toField="emissiveColor"/>
    ''' % keys
